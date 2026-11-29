"""HTTP/SSE routes for Agent Runtime execution, Playground, and Session history."""

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import decrypt_secret
from app.core.tenant import TenantContext
from app.modules.agent_config import service as agent_service
from app.modules.assets.mcp.client import RemoteMCPClient
from app.modules.assets.mcp.router import get_mcp_client
from app.modules.auth.deps import get_current_tenant
from app.modules.observability.tracer import TraceCollector
from app.modules.runtime.engine import AgentRunRequest
from app.modules.runtime.memory import DatabaseMemoryStore
from app.modules.runtime.model_gateway import ModelGateway, ModelTarget
from app.modules.runtime.models import Session, SessionMessage
from app.modules.runtime.native_engine import NativeReActEngine
from app.modules.runtime.tool_gateway import ToolGateway

router = APIRouter(prefix="/runtime", tags=["runtime"])


def get_model_gateway() -> ModelGateway:
    """FastAPI dependency returning a ModelGateway (overridable in tests)."""
    return ModelGateway()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: UUID | None = None
    release_id: UUID | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    stream: bool = True


class ChatResponse(BaseModel):
    trace_id: UUID
    session_id: UUID
    release_version: str
    content: str
    usage: dict[str, int]
    ttft_ms: int | None
    total_latency_ms: int


class SessionMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    trace_id: UUID | None
    role: str
    content: str
    tool_calls: list[dict[str, Any]] | None
    tool_call_id: str | None
    created_at: datetime


@router.get("/ping")
async def runtime_ping() -> dict[str, str]:
    """Health ping confirming runtime router is mounted."""
    return {"module": "runtime", "status": "ready"}


async def _resolve_or_create_session(
    db: AsyncSession,
    tenant: TenantContext,
    agent_id: UUID,
    release_id: UUID | None,
    session_id: UUID | None,
) -> Session:
    if session_id is not None:
        res = await db.execute(
            select(Session).where(
                Session.id == session_id,
                Session.tenant_id == tenant.tenant_id,
                Session.agent_id == agent_id,
            )
        )
        session = res.scalar_one_or_none()
        if session is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        return session

    session = Session(
        tenant_id=tenant.tenant_id,
        agent_id=agent_id,
        release_id=release_id,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def _resolve_model_targets(
    db: AsyncSession,
    tenant: TenantContext,
    snapshot: dict[str, Any],
) -> list[ModelTarget]:
    targets: list[ModelTarget] = []
    primary_provider_id = snapshot.get("model_provider_id")
    primary_model = str(snapshot.get("model_name") or "gpt-4o-mini")

    if primary_provider_id:
        provider = await agent_service.get_model_provider(
            db, tenant, UUID(str(primary_provider_id))
        )
        targets.append(
            ModelTarget(
                base_url=provider.base_url,
                api_key=decrypt_secret(provider.encrypted_api_key),
                model_name=primary_model,
                provider_type=provider.provider_type,
            )
        )

    for fb in snapshot.get("fallback_models") or []:
        fb_pid = fb.get("model_provider_id")
        fb_model = fb.get("model_name")
        if fb_pid and fb_model:
            fb_provider = await agent_service.get_model_provider(db, tenant, UUID(str(fb_pid)))
            targets.append(
                ModelTarget(
                    base_url=fb_provider.base_url,
                    api_key=decrypt_secret(fb_provider.encrypted_api_key),
                    model_name=str(fb_model),
                    provider_type=fb_provider.provider_type,
                )
            )

    if not targets:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Agent has no model_provider_id configured.",
        )
    return targets


async def _run_chat_turn(
    db: AsyncSession,
    tenant: TenantContext,
    agent_id: UUID,
    release_id: UUID | None,
    snapshot: dict[str, Any],
    payload: ChatRequest,
    source: str,
    model_gateway: ModelGateway,
    mcp_client: RemoteMCPClient,
) -> StreamingResponse | ChatResponse:
    session = await _resolve_or_create_session(
        db=db,
        tenant=tenant,
        agent_id=agent_id,
        release_id=release_id,
        session_id=payload.session_id,
    )
    targets = await _resolve_model_targets(db, tenant, snapshot)
    tool_gateway = await ToolGateway.from_snapshot(
        db=db,
        tenant=tenant,
        snapshot=snapshot,
        mcp_client=mcp_client,
    )

    trace_id = uuid4()
    tracer = TraceCollector(
        tenant=tenant,
        agent_id=agent_id,
        trace_id=trace_id,
        session_id=session.id,
        release_id=release_id,
        source=source,
        input_preview=payload.message,
    )
    memory_store = DatabaseMemoryStore(db)
    engine = NativeReActEngine(model_gateway=model_gateway)
    run_req = AgentRunRequest(
        tenant=tenant,
        agent_id=agent_id,
        session_id=session.id,
        trace_id=trace_id,
        user_input=payload.message,
        release_snapshot=snapshot,
        variables=payload.variables,
        max_steps=int(snapshot.get("max_steps", 12)),
        stream=payload.stream,
    )

    if payload.stream:

        async def _sse_generator() -> AsyncIterator[str]:
            try:
                async for ev in engine.execute_stream(
                    run_req, targets, memory_store, tracer, tool_gateway=tool_gateway
                ):
                    yield f"event: {ev.event}\ndata: {json.dumps(ev.data, ensure_ascii=False)}\n\n"
            finally:
                await tracer.flush_to_db(db)

        return StreamingResponse(_sse_generator(), media_type="text/event-stream")

    content_parts: list[str] = []
    error_detail: str | None = None
    async for ev in engine.execute_stream(
        run_req, targets, memory_store, tracer, tool_gateway=tool_gateway
    ):
        if ev.event == "token":
            content_parts.append(str(ev.data.get("delta") or ""))
        elif ev.event == "error":
            error_detail = str(ev.data.get("message") or "Runtime error")

    await tracer.flush_to_db(db)
    if error_detail is not None:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=error_detail)

    return ChatResponse(
        trace_id=trace_id,
        session_id=session.id,
        release_version=str(snapshot.get("release_version") or "draft"),
        content="".join(content_parts),
        usage={
            "prompt_tokens": tracer.prompt_tokens,
            "completion_tokens": tracer.completion_tokens,
            "total_tokens": tracer.prompt_tokens + tracer.completion_tokens,
        },
        ttft_ms=tracer.ttft_ms,
        total_latency_ms=tracer.total_latency_ms(),
    )


@router.post("/agents/{agent_id}/chat", response_model=None)
async def chat_with_release(
    agent_id: UUID,
    payload: ChatRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
    model_gateway: ModelGateway = Depends(get_model_gateway),
    mcp_client: RemoteMCPClient = Depends(get_mcp_client),
) -> StreamingResponse | ChatResponse:
    """Execute a turn against an immutable Agent Release (production endpoint)."""
    release = await agent_service.get_active_release(db, tenant, agent_id, payload.release_id)
    return await _run_chat_turn(
        db=db,
        tenant=tenant,
        agent_id=agent_id,
        release_id=release.id,
        snapshot=release.snapshot,
        payload=payload,
        source="api",
        model_gateway=model_gateway,
        mcp_client=mcp_client,
    )


@router.post("/agents/{agent_id}/playground", response_model=None)
async def playground_chat(
    agent_id: UUID,
    payload: ChatRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
    model_gateway: ModelGateway = Depends(get_model_gateway),
    mcp_client: RemoteMCPClient = Depends(get_mcp_client),
) -> StreamingResponse | ChatResponse:
    """Execute a turn against the Agent's current mutable draft_config."""
    agent = await agent_service.get_agent(db, tenant, agent_id)
    snapshot = {**agent.draft_config, "release_version": "draft"}
    return await _run_chat_turn(
        db=db,
        tenant=tenant,
        agent_id=agent_id,
        release_id=None,
        snapshot=snapshot,
        payload=payload,
        source="playground",
        model_gateway=model_gateway,
        mcp_client=mcp_client,
    )


@router.get("/sessions/{session_id}/messages", response_model=list[SessionMessageResponse])
async def get_session_messages(
    session_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[SessionMessageResponse]:
    sess_res = await db.execute(
        select(Session).where(Session.id == session_id, Session.tenant_id == tenant.tenant_id)
    )
    if sess_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    msg_res = await db.execute(
        select(SessionMessage)
        .where(
            SessionMessage.session_id == session_id,
            SessionMessage.tenant_id == tenant.tenant_id,
        )
        .order_by(SessionMessage.created_at.asc())
    )
    return [SessionMessageResponse.model_validate(m) for m in msg_res.scalars().all()]
