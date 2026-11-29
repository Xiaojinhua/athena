"""End-to-end Phase 2 tests: Skills, Knowledge Base (RAG), Remote MCP, and ReAct loop."""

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
from app.modules.assets.knowledge import models as _knowledge_models  # noqa: F401
from app.modules.assets.mcp import models as _mcp_models  # noqa: F401
from app.modules.assets.mcp.client import RemoteMCPClient
from app.modules.assets.mcp.router import get_mcp_client
from app.modules.assets.skills import models as _skills_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.observability import models as _obs_models  # noqa: F401
from app.modules.runtime import models as _runtime_models  # noqa: F401
from app.modules.runtime.model_gateway import ModelGateway
from app.modules.runtime.router import get_model_gateway
from app.modules.runtime.tool_gateway import CircuitBreaker


def _make_mock_mcp_transport() -> httpx.MockTransport:
    """Simulate a Remote MCP JSON-RPC 2.0 server exposing `get_order_status`."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-MCP-Token") == "mcp-secret-token"
        rpc = json.loads(request.content.decode("utf-8"))
        method = rpc.get("method")
        if method == "tools/list":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": rpc["id"],
                    "result": {
                        "tools": [
                            {
                                "name": "get_order_status",
                                "description": "Look up order shipping status by order_id.",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"order_id": {"type": "string"}},
                                    "required": ["order_id"],
                                },
                            }
                        ]
                    },
                },
            )
        if method == "tools/call":
            args = rpc["params"]["arguments"]
            order_id = args.get("order_id", "unknown")
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": rpc["id"],
                    "result": {
                        "content": [{"type": "text", "text": f"Order {order_id} is SHIPPED"}]
                    },
                },
            )
        return httpx.Response(400, json={"error": "unknown method"})

    return httpx.MockTransport(handler)


def _make_react_llm_transport() -> httpx.MockTransport:
    """Simulate a 2-step ReAct LLM: Step 1 calls Skill + RAG + MCP; Step 2 answers using results."""

    def handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content.decode("utf-8"))
        messages: list[dict[str, Any]] = body["messages"]
        tool_msgs = [m for m in messages if m.get("role") == "tool"]

        if not tool_msgs:
            # Verify Progressive Disclosure skill catalog is in system prompt
            assert "refund-policy" in messages[0]["content"]
            # Verify all 3 tool schemas (load_skill, search_knowledge, get_order_status) exist
            tool_names = {t["function"]["name"] for t in body.get("tools", [])}
            assert {"load_skill", "search_knowledge", "get_order_status"}.issubset(tool_names)

            delta_calls = [
                {
                    "index": 0,
                    "id": "call_skill_1",
                    "type": "function",
                    "function": {
                        "name": "load_skill",
                        "arguments": json.dumps({"slug": "refund-policy"}),
                    },
                },
                {
                    "index": 1,
                    "id": "call_rag_1",
                    "type": "function",
                    "function": {
                        "name": "search_knowledge",
                        "arguments": json.dumps({"query": "return window days", "top_k": 2}),
                    },
                },
                {
                    "index": 2,
                    "id": "call_mcp_1",
                    "type": "function",
                    "function": {
                        "name": "get_order_status",
                        "arguments": json.dumps({"order_id": "ORD-99"}),
                    },
                },
            ]
            c1 = {"choices": [{"delta": {"tool_calls": delta_calls}, "finish_reason": None}]}
            c2 = {
                "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            }
            sse = f"data: {json.dumps(c1)}\n\ndata: {json.dumps(c2)}\n\ndata: [DONE]\n\n"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

        # Step 2: verify all 3 tool outputs arrived and return final synthesized response
        combined = " ".join(m["content"] for m in tool_msgs)
        assert "Always verify order status first" in combined
        assert "30-day return window" in combined
        assert "Order ORD-99 is SHIPPED" in combined

        c1 = {
            "choices": [
                {
                    "delta": {"content": "Order ORD-99 is SHIPPED and eligible for 30-day return."},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 18},
        }
        sse = f"data: {json.dumps(c1)}\n\ndata: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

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

    llm_http = httpx.AsyncClient(transport=_make_react_llm_transport())
    mcp_http = httpx.AsyncClient(transport=_make_mock_mcp_transport())

    app = create_app()
    app.dependency_overrides[get_db_session] = override_get_db
    app.dependency_overrides[get_model_gateway] = lambda: ModelGateway(
        http_client=llm_http, max_retries_per_target=0
    )
    app.dependency_overrides[get_mcp_client] = lambda: RemoteMCPClient(http_client=mcp_http)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    await llm_http.aclose()
    await mcp_http.aclose()
    await engine.dispose()


@pytest.mark.asyncio
async def test_phase2_assets_and_multistep_react(client: AsyncClient) -> None:
    # 1. Register Tenant A
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={"email": "phase2_a@example.com", "password": "secret123", "display_name": "Alice"},
    )
    assert reg_a.status_code == 201
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    # 2. Create Skill
    skill_resp = await client.post(
        "/api/v1/assets/skills",
        headers=headers_a,
        json={
            "name": "Refund Policy SOP",
            "slug": "refund-policy",
            "description": "Standard operating procedure for handling customer refunds.",
            "instructions_md": "1. Always verify order status first.\n2. Quote return policy.",
        },
    )
    assert skill_resp.status_code == 201
    skill_id = skill_resp.json()["id"]

    # 3. Create Knowledge Base, ingest document, and verify hybrid retrieval debug
    kb_resp = await client.post(
        "/api/v1/assets/knowledge-bases",
        headers=headers_a,
        json={"name": "Support Docs", "chunk_size": 200, "chunk_overlap": 20},
    )
    assert kb_resp.status_code == 201
    kb_id = kb_resp.json()["id"]

    doc_resp = await client.post(
        f"/api/v1/assets/knowledge-bases/{kb_id}/documents",
        headers=headers_a,
        json={
            "filename": "returns.md",
            "content": "Customers enjoy a 30-day return window for all shipped orders.",
        },
    )
    assert doc_resp.status_code == 201
    assert doc_resp.json()["chunk_count"] == 1

    ret_resp = await client.post(
        f"/api/v1/assets/knowledge-bases/{kb_id}/retrieve",
        headers=headers_a,
        json={"query": "return window", "top_k": 3},
    )
    assert ret_resp.status_code == 200
    assert "30-day return window" in ret_resp.json()["results"][0]["content"]

    # 4. Register Remote MCP Server & sync tools
    mcp_resp = await client.post(
        "/api/v1/assets/mcp-servers",
        headers=headers_a,
        json={
            "name": "Order MCP",
            "transport": "streamable_http",
            "endpoint_url": "https://mock-mcp.local/mcp",
            "auth_headers": {"X-MCP-Token": "mcp-secret-token"},
        },
    )
    assert mcp_resp.status_code == 201
    mcp_id = mcp_resp.json()["id"]

    sync_resp = await client.post(f"/api/v1/assets/mcp-servers/{mcp_id}/sync", headers=headers_a)
    assert sync_resp.status_code == 200
    assert len(sync_resp.json()["cached_tools"]) == 1
    assert sync_resp.json()["cached_tools"][0]["name"] == "get_order_status"

    # 5. Create Model Provider + Agent mounting all 3 asset types + Publish Release
    prov_resp = await client.post(
        "/api/v1/model-providers",
        headers=headers_a,
        json={
            "name": "Mock LLM",
            "base_url": "https://mock-llm.local/v1",
            "api_key": "sk-mock-123456",
        },
    )
    provider_id = prov_resp.json()["id"]

    agent_resp = await client.post(
        "/api/v1/agents",
        headers=headers_a,
        json={
            "name": "Full ReAct Agent",
            "draft_config": {
                "model_provider_id": provider_id,
                "model_name": "gpt-4o-mini",
                "system_prompt": "You are a helpful support agent.",
                "skill_ids": [skill_id],
                "knowledge_base_ids": [kb_id],
                "mcp_server_ids": [mcp_id],
            },
        },
    )
    assert agent_resp.status_code == 201
    agent_id = agent_resp.json()["id"]

    rel_resp = await client.post(
        f"/api/v1/agents/{agent_id}/releases",
        headers=headers_a,
        json={"release_version": "v2.0.0"},
    )
    assert rel_resp.status_code == 201

    # 6. Run Multi-step ReAct Chat (SSE) invoking Skill + RAG + MCP concurrently!
    sse_resp = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/chat",
        headers=headers_a,
        json={"message": "Can I return order ORD-99?", "stream": True},
    )
    assert sse_resp.status_code == 200
    body = sse_resp.text
    assert "event: tool_call_start" in body
    assert "event: tool_call_result" in body
    assert "Order ORD-99 is SHIPPED and eligible for 30-day return." in body

    # 7. Verify Observability recorded LLM + Skill + RAG + MCP spans
    traces = (await client.get("/api/v1/observability/traces", headers=headers_a)).json()
    assert len(traces) == 1
    detail = (
        await client.get(f"/api/v1/observability/traces/{traces[0]['id']}", headers=headers_a)
    ).json()
    span_types = [s["span_type"] for s in detail["spans"]]
    assert span_types.count("llm") == 2
    assert "skill" in span_types
    assert "rag" in span_types
    assert "tool" in span_types

    # 8. Verify Multi-Tenant Isolation on Assets
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={"email": "phase2_b@example.com", "password": "secret123", "display_name": "Bob"},
    )
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    assert (
        await client.get(f"/api/v1/assets/skills/{skill_id}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/assets/knowledge-bases/{kb_id}/documents", headers=headers_b)
    ).status_code == 404
    assert (await client.get("/api/v1/assets/mcp-servers", headers=headers_b)).json() == []


def test_circuit_breaker_opens_after_threshold() -> None:
    breaker = CircuitBreaker(failure_threshold=3, recovery_seconds=60.0)
    assert not breaker.is_open("mcp:1")
    breaker.record_failure("mcp:1")
    breaker.record_failure("mcp:1")
    assert not breaker.is_open("mcp:1")
    breaker.record_failure("mcp:1")
    assert breaker.is_open("mcp:1")
    breaker.record_success("mcp:1")
    assert not breaker.is_open("mcp:1")
