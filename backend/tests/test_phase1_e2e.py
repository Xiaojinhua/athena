"""End-to-end Phase 1 integration tests.

Verifies the full MVP loop:
Auth (JWT + API Key) -> Model Provider (AES-GCM encrypted) -> Agent Config & Prompt Versions
-> Immutable Release -> Runtime Chat (JSON + SSE streaming + Model Fallback)
-> Session History -> Observability Traces & Spans -> Strict Multi-Tenant Isolation.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base, get_db_session
from app.main import create_app
from app.modules.agent_config import models as _agent_config_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.observability import models as _obs_models  # noqa: F401
from app.modules.runtime import models as _runtime_models  # noqa: F401
from app.modules.runtime.model_gateway import ModelGateway
from app.modules.runtime.router import get_model_gateway


def _make_mock_llm_transport() -> httpx.MockTransport:
    """Simulate an OpenAI-compatible SSE streaming endpoint with fallback test support."""

    def handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content.decode("utf-8"))
        model = body.get("model", "")
        if model == "failing-primary-model":
            return httpx.Response(status_code=503, json={"error": "upstream overloaded"})

        chunk1 = {"choices": [{"delta": {"content": "Hello "}, "finish_reason": None}]}
        chunk2 = {
            "choices": [{"delta": {"content": f"from {model}!"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 25, "completion_tokens": 8},
        }
        sse_lines = [
            f"data: {json.dumps(chunk1)}\n\n",
            f"data: {json.dumps(chunk2)}\n\n",
            "data: [DONE]\n\n",
        ]
        return httpx.Response(
            status_code=200,
            headers={"content-type": "text/event-stream"},
            content="".join(sse_lines).encode("utf-8"),
        )

    return httpx.MockTransport(handler)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    mock_http_client = httpx.AsyncClient(transport=_make_mock_llm_transport())

    def override_model_gateway() -> ModelGateway:
        return ModelGateway(http_client=mock_http_client, max_retries_per_target=0)

    app = create_app()
    app.dependency_overrides[get_db_session] = override_get_db
    app.dependency_overrides[get_model_gateway] = override_model_gateway

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    await mock_http_client.aclose()
    await engine.dispose()


@pytest.mark.asyncio
async def test_phase1_full_mvp_and_tenant_isolation(client: AsyncClient) -> None:
    # 1. Register Tenant A and login
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "secret123", "display_name": "Alice"},
    )
    assert reg_a.status_code == 201, reg_a.text
    token_a = reg_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    me_resp = await client.get("/api/v1/auth/me", headers=headers_a)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@example.com"

    # Create API Key for Tenant A
    key_resp = await client.post(
        "/api/v1/auth/api-keys",
        headers=headers_a,
        json={"name": "prod-sdk-key"},
    )
    assert key_resp.status_code == 201
    api_key_a = key_resp.json()["plaintext_key"]
    assert api_key_a.startswith("ath_")
    api_key_headers_a = {"Authorization": f"Bearer {api_key_a}"}

    # 2. Configure Model Provider (encrypted API key, masked in response)
    provider_resp = await client.post(
        "/api/v1/model-providers",
        headers=headers_a,
        json={
            "name": "OpenAI Primary",
            "provider_type": "openai_compatible",
            "base_url": "https://mock-llm.local/v1",
            "api_key": "sk-test-super-secret-1234",
            "default_models": ["gpt-4o-mini"],
        },
    )
    assert provider_resp.status_code == 201
    provider_id = provider_resp.json()["id"]
    assert provider_resp.json()["masked_api_key"] == "sk-t...1234"

    # 3. Create Agent with fallback model chain, add prompt version, and publish release
    agent_resp = await client.post(
        "/api/v1/agents",
        headers=headers_a,
        json={
            "name": "Support Bot",
            "description": "ReAct customer support agent",
            "draft_config": {
                "model_provider_id": provider_id,
                "model_name": "failing-primary-model",
                "fallback_models": [
                    {"model_provider_id": provider_id, "model_name": "gpt-4o-fallback"}
                ],
                "system_prompt": "You are {{role}}.",
            },
        },
    )
    assert agent_resp.status_code == 201
    agent_id = agent_resp.json()["id"]

    pv_resp = await client.post(
        f"/api/v1/agents/{agent_id}/prompts",
        headers=headers_a,
        json={
            "system_prompt": "You are {{role}}, always answer concisely.",
            "commit_message": "v2 concise prompt",
        },
    )
    assert pv_resp.status_code == 201
    assert pv_resp.json()["version_num"] == 2

    rel_resp = await client.post(
        f"/api/v1/agents/{agent_id}/releases",
        headers=headers_a,
        json={"release_version": "v1.0.0", "prompt_version_id": pv_resp.json()["id"]},
    )
    assert rel_resp.status_code == 201
    assert rel_resp.json()["release_version"] == "v1.0.0"

    # 4. Call Runtime Release Chat (non-streaming JSON) using API Key & verify automatic fallback!
    chat_resp = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/chat",
        headers=api_key_headers_a,
        json={"message": "Hi there", "variables": {"role": "Athena Assistant"}, "stream": False},
    )
    assert chat_resp.status_code == 200, chat_resp.text
    chat_data = chat_resp.json()
    assert chat_data["content"] == "Hello from gpt-4o-fallback!"
    assert chat_data["usage"]["total_tokens"] == 33
    session_id = chat_data["session_id"]
    trace_id = chat_data["trace_id"]

    # 5. Call Runtime SSE Streaming in the same session
    sse_resp = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/chat",
        headers=api_key_headers_a,
        json={"message": "Second turn", "session_id": session_id, "stream": True},
    )
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    sse_body = sse_resp.text
    assert "event: meta" in sse_body
    assert "event: token" in sse_body
    assert "event: done" in sse_body

    # 6. Verify Session History persisted across both turns (2 user + 2 assistant = 4 messages)
    msgs_resp = await client.get(
        f"/api/v1/runtime/sessions/{session_id}/messages", headers=headers_a
    )
    assert msgs_resp.status_code == 200
    assert len(msgs_resp.json()) == 4

    # 7. Verify Observability Traces & Spans
    traces_resp = await client.get("/api/v1/observability/traces", headers=headers_a)
    assert traces_resp.status_code == 200
    assert len(traces_resp.json()) == 2

    trace_detail_resp = await client.get(
        f"/api/v1/observability/traces/{trace_id}", headers=headers_a
    )
    assert trace_detail_resp.status_code == 200
    detail = trace_detail_resp.json()
    assert detail["status"] == "ok"
    assert len(detail["spans"]) == 1
    assert detail["spans"][0]["span_type"] == "llm"
    assert detail["spans"][0]["attributes"]["model"] == "gpt-4o-fallback"

    # 8. Strict Multi-Tenant Isolation: Register Tenant B and verify zero cross-tenant access
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "secret123", "display_name": "Bob"},
    )
    assert reg_b.status_code == 201
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    assert (await client.get(f"/api/v1/agents/{agent_id}", headers=headers_b)).status_code == 404
    assert (
        await client.get(f"/api/v1/runtime/sessions/{session_id}/messages", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/observability/traces/{trace_id}", headers=headers_b)
    ).status_code == 404
    assert (await client.get("/api/v1/observability/traces", headers=headers_b)).json() == []
