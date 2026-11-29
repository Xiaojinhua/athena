"""End-to-end Phase 4 tests: Redis Streams Worker, Token-Bucket Rate Limiter, and OpenAI API."""

import json
from collections.abc import AsyncIterator
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base, get_db_session
from app.core.queue import InMemoryTaskQueue, QueuedMessage, TaskEnvelope
from app.core.rate_limit import InMemoryTokenBucketLimiter, RateLimitDecision
from app.core.redis import STREAM_KNOWLEDGE_INGEST, STREAM_TRACES
from app.main import create_app
from app.modules.agent_config import models as _agent_config_models  # noqa: F401
from app.modules.assets.knowledge import models as _knowledge_models  # noqa: F401
from app.modules.assets.mcp import models as _mcp_models  # noqa: F401
from app.modules.assets.mcp.client import RemoteMCPClient
from app.modules.assets.mcp.router import get_mcp_client
from app.modules.assets.skills import models as _skills_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.evaluation import models as _eval_models  # noqa: F401
from app.modules.observability.models import Trace
from app.modules.runtime import models as _runtime_models  # noqa: F401
from app.modules.runtime.model_gateway import ModelGateway
from app.modules.runtime.router import get_model_gateway, get_rate_limiter
from app.workers.runner import StreamWorker


def _make_simple_llm_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        c1 = {"choices": [{"delta": {"content": "OpenAI "}, "finish_reason": None}]}
        c2 = {
            "choices": [{"delta": {"content": "compatible!"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5},
        }
        sse = f"data: {json.dumps(c1)}\n\ndata: {json.dumps(c2)}\n\ndata: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    return httpx.MockTransport(handler)


class _StrictOneShotLimiter:
    """Allows exactly 1 request per tenant, then rejects with Retry-After=2.0s."""

    def __init__(self) -> None:
        self._inner = InMemoryTokenBucketLimiter()

    async def allow(
        self,
        key: str,
        capacity: float,
        refill_per_sec: float,
        cost: float = 1.0,
    ) -> RateLimitDecision:
        del capacity, refill_per_sec
        return await self._inner.allow(key=key, capacity=1.0, refill_per_sec=0.0001, cost=cost)


@pytest.mark.asyncio
async def test_stream_worker_microbatch_retry_claim_and_dlq() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    queue = InMemoryTaskQueue()
    worker = StreamWorker(queue=queue, session_factory=session_factory, max_retries=2)

    tenant_id = uuid4()
    user_id = uuid4()
    agent_id = uuid4()

    # 1. Publish 2 traces and verify micro-batch persistence + PII redaction
    for i in range(2):
        await queue.publish(
            STREAM_TRACES,
            TaskEnvelope(
                tenant_id=tenant_id,
                user_id=user_id,
                task_type="trace",
                payload={
                    "trace_id": str(uuid4()),
                    "agent_id": str(agent_id),
                    "input_preview": f"msg {i} from test@example.com",
                    "output_preview": "ok",
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "spans": [{"span_type": "llm", "name": "llm.chat", "latency_ms": 50}],
                },
            ),
        )

    flushed = await worker.process_trace_batch_once(count=10, block_ms=0)
    assert flushed == 2

    async with session_factory() as db:
        rows = list((await db.execute(select(Trace))).scalars().all())
        assert len(rows) == 2
        assert all("[REDACTED_EMAIL]" in r.input_preview for r in rows)

    # 2. Poison-pill task -> fails -> reclaimed via XAUTOCLAIM -> moved to DLQ after max_retries
    attempts = 0

    async def failing_handler(msg: QueuedMessage, db: AsyncSession) -> None:
        nonlocal attempts
        del msg, db
        attempts += 1
        raise RuntimeError("transient or permanent failure")

    worker.register_handler(STREAM_KNOWLEDGE_INGEST, failing_handler)
    await queue.publish(
        STREAM_KNOWLEDGE_INGEST,
        TaskEnvelope(
            tenant_id=tenant_id,
            user_id=user_id,
            task_type="ingest",
            payload={"doc_id": "bad-doc"},
        ),
    )

    # Attempt 1 (retry_count=0 -> stays in PEL)
    assert await worker.process_stream_once(STREAM_KNOWLEDGE_INGEST, count=5, block_ms=0) == 0
    assert attempts == 1
    assert not queue.dlq

    # Attempt 2 via reclaim_stale_once (retry_count=1 -> stays in PEL)
    assert await worker.reclaim_stale_once(STREAM_KNOWLEDGE_INGEST, min_idle_ms=0) == 0
    assert attempts == 2
    assert not queue.dlq

    # Attempt 3 via reclaim_stale_once (retry_count=2 >= max_retries -> moved to DLQ!)
    assert await worker.reclaim_stale_once(STREAM_KNOWLEDGE_INGEST, min_idle_ms=0) == 0
    assert attempts == 3
    dlq_entries = queue.dlq.get(f"{STREAM_KNOWLEDGE_INGEST}:dlq", [])
    assert len(dlq_entries) == 1
    assert "transient or permanent failure" in dlq_entries[0][1]

    await engine.dispose()


@pytest.mark.asyncio
async def test_openai_compatible_endpoint_and_rate_limiting() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    llm_http = httpx.AsyncClient(transport=_make_simple_llm_transport())
    limiter = InMemoryTokenBucketLimiter()

    app = create_app()
    app.dependency_overrides[get_db_session] = override_get_db
    app.dependency_overrides[get_model_gateway] = lambda: ModelGateway(
        http_client=llm_http, max_retries_per_target=0
    )
    app.dependency_overrides[get_mcp_client] = lambda: RemoteMCPClient()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={"email": "p4@example.com", "password": "secret123", "display_name": "P4"},
        )
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        prov_id = (
            await client.post(
                "/api/v1/model-providers",
                headers=headers,
                json={"name": "Mock", "base_url": "https://mock.local/v1", "api_key": "sk-123456"},
            )
        ).json()["id"]

        agent_id = (
            await client.post(
                "/api/v1/agents",
                headers=headers,
                json={
                    "name": "OpenAI Compat Agent",
                    "draft_config": {"model_provider_id": prov_id, "model_name": "gpt-4o-mini"},
                },
            )
        ).json()["id"]

        await client.post(
            f"/api/v1/agents/{agent_id}/releases",
            headers=headers,
            json={"release_version": "v1.0.0"},
        )

        # 1. OpenAI-compatible non-streaming JSON
        oai_resp = await client.post(
            "/api/v1/runtime/openai/chat/completions",
            headers=headers,
            json={
                "model": agent_id,
                "messages": [{"role": "user", "content": "Hello via OpenAI SDK"}],
                "stream": False,
            },
        )
        assert oai_resp.status_code == 200, oai_resp.text
        oai_data = oai_resp.json()
        assert oai_data["object"] == "chat.completion"
        assert oai_data["choices"][0]["message"]["content"] == "OpenAI compatible!"
        assert oai_data["usage"]["total_tokens"] == 17

        # 2. OpenAI-compatible streaming SSE
        oai_sse = await client.post(
            "/api/v1/runtime/openai/chat/completions",
            headers=headers,
            json={
                "model": agent_id,
                "messages": [{"role": "user", "content": "Stream via OpenAI SDK"}],
                "stream": True,
            },
        )
        assert oai_sse.status_code == 200
        assert "chat.completion.chunk" in oai_sse.text
        assert "data: [DONE]" in oai_sse.text

        # 3. Verify 429 Too Many Requests with Retry-After when tenant exceeds rate limit
        strict_limiter = _StrictOneShotLimiter()
        app.dependency_overrides[get_rate_limiter] = lambda: strict_limiter

        ok_resp = await client.post(
            f"/api/v1/runtime/agents/{agent_id}/chat",
            headers=headers,
            json={"message": "First allowed", "stream": False},
        )
        assert ok_resp.status_code == 200

        blocked_resp = await client.post(
            f"/api/v1/runtime/agents/{agent_id}/chat",
            headers=headers,
            json={"message": "Second throttled", "stream": False},
        )
        assert blocked_resp.status_code == 429
        assert "retry-after" in blocked_resp.headers

    await llm_http.aclose()
    await engine.dispose()
