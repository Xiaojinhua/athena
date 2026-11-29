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
    TraceDetailResponse,
    TraceSpanResponse,
    TraceSummaryResponse,
)

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/ping")
async def observability_ping() -> dict[str, str]:
    """Health ping confirming observability router is mounted."""
    return {"module": "observability", "status": "ready"}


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
