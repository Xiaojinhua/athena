"""HTTP routes for Trace lookup and Span tree inspection."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.auth.deps import get_current_tenant
from app.modules.observability.models import Trace, TraceSpan
from app.modules.observability.schemas import (
    MetricsOverviewResponse,
    TraceDetailResponse,
    TraceSpanResponse,
    TraceSummaryResponse,
)

router = APIRouter(prefix="/observability", tags=["observability"])


def _percentile(sorted_values: list[int], pct: float) -> int:
    if not sorted_values:
        return 0
    idx = min(len(sorted_values) - 1, max(0, int(round((pct / 100.0) * (len(sorted_values) - 1)))))
    return sorted_values[idx]


@router.get("/ping")
async def observability_ping() -> dict[str, str]:
    """Health ping confirming observability router is mounted."""
    return {"module": "observability", "status": "ready"}


@router.get("/metrics/overview", response_model=MetricsOverviewResponse)
async def get_metrics_overview(
    agent_id: UUID | None = Query(default=None),
    source: str | None = Query(default=None),
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> MetricsOverviewResponse:
    stmt = select(Trace).where(Trace.tenant_id == tenant.tenant_id)
    if agent_id is not None:
        stmt = stmt.where(Trace.agent_id == agent_id)
    if source is not None:
        stmt = stmt.where(Trace.source == source)

    traces = list((await db.execute(stmt)).scalars().all())
    total = len(traces)
    if total == 0:
        return MetricsOverviewResponse(
            total_traces=0,
            error_count=0,
            error_rate=0.0,
            avg_ttft_ms=None,
            p50_latency_ms=0,
            p95_latency_ms=0,
            p99_latency_ms=0,
            total_prompt_tokens=0,
            total_completion_tokens=0,
            total_tokens=0,
            estimated_cost_usd=0.0,
        )

    errors = sum(1 for t in traces if t.status != "ok")
    ttfts = [t.ttft_ms for t in traces if t.ttft_ms is not None]
    latencies = sorted(t.total_latency_ms for t in traces)
    prompt_tokens = sum(t.prompt_tokens for t in traces)
    completion_tokens = sum(t.completion_tokens for t in traces)
    cost = round(sum(t.estimated_cost_usd for t in traces), 6)

    return MetricsOverviewResponse(
        total_traces=total,
        error_count=errors,
        error_rate=round(errors / total, 4),
        avg_ttft_ms=round(sum(ttfts) / len(ttfts), 2) if ttfts else None,
        p50_latency_ms=_percentile(latencies, 50),
        p95_latency_ms=_percentile(latencies, 95),
        p99_latency_ms=_percentile(latencies, 99),
        total_prompt_tokens=prompt_tokens,
        total_completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        estimated_cost_usd=cost,
    )


@router.get("/traces", response_model=list[TraceSummaryResponse])
async def list_traces(
    agent_id: UUID | None = Query(default=None),
    session_id: UUID | None = Query(default=None),
    trace_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[TraceSummaryResponse]:
    stmt = select(Trace).where(Trace.tenant_id == tenant.tenant_id)
    if agent_id is not None:
        stmt = stmt.where(Trace.agent_id == agent_id)
    if session_id is not None:
        stmt = stmt.where(Trace.session_id == session_id)
    if trace_status is not None:
        stmt = stmt.where(Trace.status == trace_status)
    stmt = stmt.order_by(Trace.created_at.desc()).limit(limit)

    result = await db.execute(stmt)
    return [TraceSummaryResponse.model_validate(t) for t in result.scalars().all()]


@router.get("/traces/{trace_id}", response_model=TraceDetailResponse)
async def get_trace_detail(
    trace_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> TraceDetailResponse:
    trace_res = await db.execute(
        select(Trace).where(Trace.id == trace_id, Trace.tenant_id == tenant.tenant_id)
    )
    trace = trace_res.scalar_one_or_none()
    if trace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trace not found.")

    spans_res = await db.execute(
        select(TraceSpan)
        .where(TraceSpan.trace_id == trace_id, TraceSpan.tenant_id == tenant.tenant_id)
        .order_by(TraceSpan.started_at.asc())
    )
    spans = [TraceSpanResponse.model_validate(s) for s in spans_res.scalars().all()]

    return TraceDetailResponse(
        **TraceSummaryResponse.model_validate(trace).model_dump(),
        spans=spans,
    )
