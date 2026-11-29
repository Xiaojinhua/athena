"""Evaluation Dataset CRUD, Trace feedback import, batch EvalRun execution, and comparison."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.agent_config import service as agent_service
from app.modules.assets.mcp.client import RemoteMCPClient
from app.modules.evaluation.evaluators import EvalContext, evaluate_rule
from app.modules.evaluation.models import EvalCase, EvalDataset, EvalRun, EvalRunResult
from app.modules.evaluation.schemas import (
    EvalCaseCreateRequest,
    EvalCompareItem,
    EvalDatasetCreateRequest,
    EvalRunCreateRequest,
)
from app.modules.observability.models import Trace
from app.modules.observability.tracer import TraceCollector
from app.modules.runtime.engine import AgentRunRequest
from app.modules.runtime.memory import DatabaseMemoryStore
from app.modules.runtime.model_gateway import ModelGateway
from app.modules.runtime.models import Session
from app.modules.runtime.native_engine import NativeReActEngine
from app.modules.runtime.router import _resolve_model_targets
from app.modules.runtime.tool_gateway import ToolGateway


async def create_dataset(
    db: AsyncSession, tenant: TenantContext, payload: EvalDatasetCreateRequest
) -> EvalDataset:
    ds = EvalDataset(
        tenant_id=tenant.tenant_id,
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return ds


async def list_datasets(db: AsyncSession, tenant: TenantContext) -> list[EvalDataset]:
    res = await db.execute(
        select(EvalDataset)
        .where(EvalDataset.tenant_id == tenant.tenant_id)
        .order_by(EvalDataset.created_at.desc())
    )
    return list(res.scalars().all())


async def get_dataset(db: AsyncSession, tenant: TenantContext, dataset_id: UUID) -> EvalDataset:
    res = await db.execute(
        select(EvalDataset).where(
            EvalDataset.id == dataset_id, EvalDataset.tenant_id == tenant.tenant_id
        )
    )
    ds = res.scalar_one_or_none()
    if ds is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    return ds


async def create_case(
    db: AsyncSession,
    tenant: TenantContext,
    dataset_id: UUID,
    payload: EvalCaseCreateRequest,
) -> EvalCase:
    """Create an EvalCase, optionally importing input/output directly from a production Trace."""
    await get_dataset(db, tenant, dataset_id)
    input_data = dict(payload.input_data or {})
    expected_output = payload.expected_output

    if payload.source_trace_id is not None:
        tr_res = await db.execute(
            select(Trace).where(
                Trace.id == payload.source_trace_id,
                Trace.tenant_id == tenant.tenant_id,
            )
        )
        trace = tr_res.scalar_one_or_none()
        if trace is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Source trace not found."
            )
        if not input_data.get("message"):
            input_data["message"] = trace.input_preview
        if expected_output is None and trace.output_preview:
            expected_output = trace.output_preview

    if not input_data.get("message"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either input_data.message or source_trace_id is required.",
        )

    case = EvalCase(
        tenant_id=tenant.tenant_id,
        dataset_id=dataset_id,
        input_data=input_data,
        expected_output=expected_output,
        expected_tools=payload.expected_tools,
        source_trace_id=payload.source_trace_id,
        tags=payload.tags,
    )
    db.add(case)
    await db.commit()
    await db.refresh(case)
    return case


async def list_cases(db: AsyncSession, tenant: TenantContext, dataset_id: UUID) -> list[EvalCase]:
    await get_dataset(db, tenant, dataset_id)
    res = await db.execute(
        select(EvalCase)
        .where(EvalCase.tenant_id == tenant.tenant_id, EvalCase.dataset_id == dataset_id)
        .order_by(EvalCase.created_at.asc())
    )
    return list(res.scalars().all())


async def execute_eval_run(
    db: AsyncSession,
    tenant: TenantContext,
    payload: EvalRunCreateRequest,
    model_gateway: ModelGateway,
    mcp_client: RemoteMCPClient,
) -> tuple[EvalRun, list[EvalRunResult]]:
    """Run all cases in a Dataset against an Agent Release or Draft and compute summary metrics."""
    cases = await list_cases(db, tenant, payload.dataset_id)
    if not cases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset has no evaluation cases.",
        )

    release_id: UUID | None = None
    if payload.use_draft:
        agent = await agent_service.get_agent(db, tenant, payload.agent_id)
        snapshot = {**agent.draft_config, "release_version": "draft"}
        release_version = "draft"
    else:
        release = await agent_service.get_active_release(
            db, tenant, payload.agent_id, payload.release_id
        )
        release_id = release.id
        snapshot = release.snapshot
        release_version = release.release_version

    targets = await _resolve_model_targets(db, tenant, snapshot)
    tool_gateway = await ToolGateway.from_snapshot(
        db=db, tenant=tenant, snapshot=snapshot, mcp_client=mcp_client
    )
    evaluator_dicts = [e.model_dump() for e in payload.evaluators]

    run = EvalRun(
        tenant_id=tenant.tenant_id,
        dataset_id=payload.dataset_id,
        agent_id=payload.agent_id,
        release_id=release_id,
        release_version=release_version,
        evaluator_configs=evaluator_dicts,
        status="running",
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    engine = NativeReActEngine(model_gateway=model_gateway)
    memory_store = DatabaseMemoryStore(db)
    results: list[EvalRunResult] = []
    sem = asyncio.Semaphore(payload.max_concurrency)

    for case in cases:
        async with sem:
            res_row = await _run_single_case(
                db=db,
                tenant=tenant,
                run=run,
                case=case,
                snapshot=snapshot,
                targets=targets,
                tool_gateway=tool_gateway,
                engine=engine,
                memory_store=memory_store,
                model_gateway=model_gateway,
                evaluator_dicts=evaluator_dicts,
            )
            results.append(res_row)

    run.summary_metrics = _aggregate_summary(results, evaluator_dicts)
    run.status = "completed"
    run.finished_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(run)
    return run, results


async def _run_single_case(
    db: AsyncSession,
    tenant: TenantContext,
    run: EvalRun,
    case: EvalCase,
    snapshot: dict[str, Any],
    targets: list[Any],
    tool_gateway: ToolGateway,
    engine: NativeReActEngine,
    memory_store: DatabaseMemoryStore,
    model_gateway: ModelGateway,
    evaluator_dicts: list[dict[str, Any]],
) -> EvalRunResult:
    session = Session(
        tenant_id=tenant.tenant_id,
        agent_id=run.agent_id,
        release_id=run.release_id,
        title=f"eval:{run.id}",
    )
    db.add(session)
    await db.flush()

    user_input = str(case.input_data.get("message") or "")
    variables = case.input_data.get("variables") or {}
    trace_id = uuid4()
    tracer = TraceCollector(
        tenant=tenant,
        agent_id=run.agent_id,
        trace_id=trace_id,
        session_id=session.id,
        release_id=run.release_id,
        source="eval",
        input_preview=user_input,
    )
    run_req = AgentRunRequest(
        tenant=tenant,
        agent_id=run.agent_id,
        session_id=session.id,
        trace_id=trace_id,
        user_input=user_input,
        release_snapshot=snapshot,
        variables=variables,
        max_steps=int(snapshot.get("max_steps", 12)),
        stream=False,
    )

    tokens_out: list[str] = []
    invoked_tools: list[str] = []
    error_msg: str | None = None

    async for ev in engine.execute_stream(
        run_req, targets, memory_store, tracer, tool_gateway=tool_gateway
    ):
        if ev.event == "token":
            tokens_out.append(str(ev.data.get("delta") or ""))
        elif ev.event == "tool_call_start":
            invoked_tools.append(str(ev.data.get("tool_name") or ""))
        elif ev.event == "error":
            error_msg = str(ev.data.get("message") or "Unknown error")

    await tracer.flush_to_db(db)
    actual_output = "".join(tokens_out)
    latency_ms = tracer.total_latency_ms()
    total_tokens = tracer.prompt_tokens + tracer.completion_tokens

    eval_ctx = EvalContext(
        user_input=user_input,
        expected_output=case.expected_output,
        expected_tools=case.expected_tools,
        actual_output=actual_output,
        invoked_tools=invoked_tools,
        latency_ms=latency_ms,
        error=error_msg,
    )
    scores: dict[str, Any] = {}
    for cfg in evaluator_dicts:
        ev_type = str(cfg["type"])
        ev_params = cfg.get("params") or {}
        score = await evaluate_rule(
            eval_type=ev_type,
            params=ev_params,
            ctx=eval_ctx,
            model_gateway=model_gateway,
            judge_targets=targets,
        )
        scores[ev_type] = score.to_dict()

    row = EvalRunResult(
        tenant_id=tenant.tenant_id,
        run_id=run.id,
        case_id=case.id,
        trace_id=trace_id,
        actual_output=actual_output,
        invoked_tools=invoked_tools,
        scores=scores,
        latency_ms=latency_ms,
        total_tokens=total_tokens,
        error=error_msg,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def _aggregate_summary(
    results: list[EvalRunResult], evaluator_dicts: list[dict[str, Any]]
) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {"total_cases": 0}

    avg_latency = round(sum(r.latency_ms for r in results) / total, 2)
    total_tokens = sum(r.total_tokens for r in results)
    evaluator_summary: dict[str, dict[str, float]] = {}

    for cfg in evaluator_dicts:
        ev_type = str(cfg["type"])
        vals = [float(r.scores.get(ev_type, {}).get("score", 0.0)) for r in results]
        passed = [1.0 if r.scores.get(ev_type, {}).get("passed") else 0.0 for r in results]
        evaluator_summary[ev_type] = {
            "avg_score": round(sum(vals) / total, 4),
            "pass_rate": round(sum(passed) / total, 4),
        }

    return {
        "total_cases": total,
        "avg_latency_ms": avg_latency,
        "total_tokens": total_tokens,
        "evaluators": evaluator_summary,
    }


async def get_eval_run_detail(
    db: AsyncSession, tenant: TenantContext, run_id: UUID
) -> tuple[EvalRun, list[EvalRunResult]]:
    run_res = await db.execute(
        select(EvalRun).where(EvalRun.id == run_id, EvalRun.tenant_id == tenant.tenant_id)
    )
    run = run_res.scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Eval run not found.")

    res_rows = await db.execute(
        select(EvalRunResult)
        .where(EvalRunResult.run_id == run_id, EvalRunResult.tenant_id == tenant.tenant_id)
        .order_by(EvalRunResult.created_at.asc())
    )
    return run, list(res_rows.scalars().all())


async def compare_eval_runs(
    db: AsyncSession, tenant: TenantContext, run_ids: list[UUID]
) -> list[EvalCompareItem]:
    if not run_ids:
        return []
    res = await db.execute(
        select(EvalRun).where(EvalRun.tenant_id == tenant.tenant_id, EvalRun.id.in_(run_ids))
    )
    runs_by_id = {r.id: r for r in res.scalars().all()}
    items: list[EvalCompareItem] = []
    for rid in run_ids:
        r = runs_by_id.get(rid)
        if r is not None:
            items.append(
                EvalCompareItem(
                    run_id=r.id,
                    agent_id=r.agent_id,
                    release_version=r.release_version,
                    status=r.status,
                    summary_metrics=r.summary_metrics,
                )
            )
    return items
