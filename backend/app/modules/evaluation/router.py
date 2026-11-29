"""HTTP routes for Evaluation datasets, cases, batch runs, and comparisons."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.assets.mcp.client import RemoteMCPClient
from app.modules.assets.mcp.router import get_mcp_client
from app.modules.auth.deps import get_current_tenant
from app.modules.evaluation import service
from app.modules.evaluation.schemas import (
    EvalCaseCreateRequest,
    EvalCaseResponse,
    EvalCompareResponse,
    EvalDatasetCreateRequest,
    EvalDatasetResponse,
    EvalRunCreateRequest,
    EvalRunDetailResponse,
    EvalRunResultResponse,
    EvalRunSummaryResponse,
)
from app.modules.runtime.model_gateway import ModelGateway
from app.modules.runtime.router import get_model_gateway

router = APIRouter(prefix="/eval", tags=["evaluation"])


@router.get("/ping")
async def evaluation_ping() -> dict[str, str]:
    """Health ping confirming evaluation router is mounted."""
    return {"module": "evaluation", "status": "ready"}


@router.post("/datasets", response_model=EvalDatasetResponse, status_code=status.HTTP_201_CREATED)
async def create_dataset(
    payload: EvalDatasetCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> EvalDatasetResponse:
    ds = await service.create_dataset(db, tenant, payload)
    return EvalDatasetResponse.model_validate(ds)


@router.get("/datasets", response_model=list[EvalDatasetResponse])
async def list_datasets(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[EvalDatasetResponse]:
    items = await service.list_datasets(db, tenant)
    return [EvalDatasetResponse.model_validate(d) for d in items]


@router.post(
    "/datasets/{dataset_id}/cases",
    response_model=EvalCaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_case(
    dataset_id: UUID,
    payload: EvalCaseCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> EvalCaseResponse:
    case = await service.create_case(db, tenant, dataset_id, payload)
    return EvalCaseResponse.model_validate(case)


@router.get("/datasets/{dataset_id}/cases", response_model=list[EvalCaseResponse])
async def list_cases(
    dataset_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[EvalCaseResponse]:
    cases = await service.list_cases(db, tenant, dataset_id)
    return [EvalCaseResponse.model_validate(c) for c in cases]


@router.post("/runs", response_model=EvalRunDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_eval_run(
    payload: EvalRunCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
    model_gateway: ModelGateway = Depends(get_model_gateway),
    mcp_client: RemoteMCPClient = Depends(get_mcp_client),
) -> EvalRunDetailResponse:
    run, results = await service.execute_eval_run(
        db=db,
        tenant=tenant,
        payload=payload,
        model_gateway=model_gateway,
        mcp_client=mcp_client,
    )
    return EvalRunDetailResponse(
        **EvalRunSummaryResponse.model_validate(run).model_dump(),
        results=[EvalRunResultResponse.model_validate(r) for r in results],
    )


@router.get("/runs/compare", response_model=EvalCompareResponse)
async def compare_runs(
    run_ids: str = Query(description="Comma-separated list of EvalRun UUIDs"),
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> EvalCompareResponse:
    try:
        parsed_ids = [UUID(x.strip()) for x in run_ids.split(",") if x.strip()]
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid UUID in run_ids."
        ) from exc
    items = await service.compare_eval_runs(db, tenant, parsed_ids)
    return EvalCompareResponse(runs=items)


@router.get("/runs/{run_id}", response_model=EvalRunDetailResponse)
async def get_eval_run(
    run_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> EvalRunDetailResponse:
    run, results = await service.get_eval_run_detail(db, tenant, run_id)
    return EvalRunDetailResponse(
        **EvalRunSummaryResponse.model_validate(run).model_dump(),
        results=[EvalRunResultResponse.model_validate(r) for r in results],
    )
