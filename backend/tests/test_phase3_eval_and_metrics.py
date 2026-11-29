"""End-to-end Phase 3 tests: Evaluation Center, Trace feedback, LLM Judge, Metrics, and PII."""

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
from app.modules.evaluation import models as _eval_models  # noqa: F401
from app.modules.observability import models as _obs_models  # noqa: F401
from app.modules.runtime import models as _runtime_models  # noqa: F401
from app.modules.runtime.model_gateway import ModelGateway
from app.modules.runtime.router import get_model_gateway


def _make_eval_llm_transport() -> httpx.MockTransport:
    """Mock LLM serving both Agent turns (v1 vs v2 prompt) and LLM-as-a-Judge scoring."""

    def handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content.decode("utf-8"))
        messages: list[dict[str, Any]] = body["messages"]
        first_msg = messages[0]["content"]

        # LLM-as-a-Judge call
        if "impartial AI evaluator" in first_msg:
            score = 0.95 if "Athena v2" in first_msg else 0.45
            judge_json = json.dumps({"score": score, "reason": "Automated rubric evaluation"})
            chunk = {
                "choices": [{"delta": {"content": judge_json}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 12},
            }
            sse = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

        # Agent inference call
        if "VERSION_TWO" in first_msg:
            reply = "Athena v2 confirmed: refund takes 3 business days."
        else:
            reply = "v1 reply: please check support."

        chunk = {
            "choices": [{"delta": {"content": reply}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 10},
        }
        sse = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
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

    llm_http = httpx.AsyncClient(transport=_make_eval_llm_transport())

    app = create_app()
    app.dependency_overrides[get_db_session] = override_get_db
    app.dependency_overrides[get_model_gateway] = lambda: ModelGateway(
        http_client=llm_http, max_retries_per_target=0
    )
    app.dependency_overrides[get_mcp_client] = lambda: RemoteMCPClient()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    await llm_http.aclose()
    await engine.dispose()


@pytest.mark.asyncio
async def test_phase3_eval_pipeline_metrics_and_pii(client: AsyncClient) -> None:
    # 1. Register Tenant A
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={"email": "eval_a@example.com", "password": "secret123", "display_name": "Alice"},
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    # 2. Create Provider + Agent + two Releases (v1.0.0 and v2.0.0)
    prov_id = (
        await client.post(
            "/api/v1/model-providers",
            headers=headers_a,
            json={
                "name": "Eval LLM",
                "base_url": "https://mock-llm.local/v1",
                "api_key": "sk-eval-key-123456",
            },
        )
    ).json()["id"]

    agent_id = (
        await client.post(
            "/api/v1/agents",
            headers=headers_a,
            json={
                "name": "Refund Agent",
                "draft_config": {
                    "model_provider_id": prov_id,
                    "model_name": "gpt-4o-mini",
                    "system_prompt": "VERSION_ONE prompt",
                },
            },
        )
    ).json()["id"]

    rel_v1 = (
        await client.post(
            f"/api/v1/agents/{agent_id}/releases",
            headers=headers_a,
            json={"release_version": "v1.0.0"},
        )
    ).json()["id"]

    await client.post(
        f"/api/v1/agents/{agent_id}/prompts",
        headers=headers_a,
        json={"system_prompt": "VERSION_TWO prompt"},
    )
    rel_v2 = (
        await client.post(
            f"/api/v1/agents/{agent_id}/releases",
            headers=headers_a,
            json={"release_version": "v2.0.0"},
        )
    ).json()["id"]

    # 3. Run one live chat containing PII (email + API key) and verify redaction in Trace
    live_chat = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/chat",
        headers=headers_a,
        json={
            "message": "Refund status? Contact alice@corp.com key sk-secret1234567890",
            "release_id": rel_v1,
            "stream": False,
        },
    )
    assert live_chat.status_code == 200
    live_trace_id = live_chat.json()["trace_id"]

    trace_detail = (
        await client.get(f"/api/v1/observability/traces/{live_trace_id}", headers=headers_a)
    ).json()
    assert "[REDACTED_EMAIL]" in trace_detail["input_preview"]
    assert "[REDACTED_API_KEY]" in trace_detail["input_preview"]
    assert "alice@corp.com" not in trace_detail["input_preview"]

    # 4. Create Eval Dataset and add cases (1 manual + 1 imported from live Trace)
    ds_id = (
        await client.post(
            "/api/v1/eval/datasets",
            headers=headers_a,
            json={"name": "Refund Regression Set", "description": "Golden refund QA"},
        )
    ).json()["id"]

    case1 = await client.post(
        f"/api/v1/eval/datasets/{ds_id}/cases",
        headers=headers_a,
        json={
            "input_data": {"message": "How long does a refund take?"},
            "expected_output": "3 business days",
            "tags": ["refund"],
        },
    )
    assert case1.status_code == 201

    case2 = await client.post(
        f"/api/v1/eval/datasets/{ds_id}/cases",
        headers=headers_a,
        json={
            "source_trace_id": live_trace_id,
            "expected_output": "3 business days",
            "tags": ["from_trace"],
        },
    )
    assert case2.status_code == 201
    assert case2.json()["source_trace_id"] == live_trace_id

    # 5. Execute EvalRun on v1.0.0 and v2.0.0 with rule + LLM-as-a-Judge evaluators
    evaluators = [
        {"type": "contains"},
        {"type": "latency_lt_ms", "params": {"max_ms": 5000}},
        {"type": "llm_judge", "params": {"pass_threshold": 0.7}},
    ]
    run_v1 = await client.post(
        "/api/v1/eval/runs",
        headers=headers_a,
        json={
            "dataset_id": ds_id,
            "agent_id": agent_id,
            "release_id": rel_v1,
            "evaluators": evaluators,
        },
    )
    assert run_v1.status_code == 201
    run_v1_data = run_v1.json()
    assert run_v1_data["summary_metrics"]["evaluators"]["contains"]["pass_rate"] == 0.0
    assert run_v1_data["summary_metrics"]["evaluators"]["llm_judge"]["avg_score"] == 0.45

    run_v2 = await client.post(
        "/api/v1/eval/runs",
        headers=headers_a,
        json={
            "dataset_id": ds_id,
            "agent_id": agent_id,
            "release_id": rel_v2,
            "evaluators": evaluators,
        },
    )
    assert run_v2.status_code == 201
    run_v2_data = run_v2.json()
    assert run_v2_data["summary_metrics"]["evaluators"]["contains"]["pass_rate"] == 1.0
    assert run_v2_data["summary_metrics"]["evaluators"]["llm_judge"]["avg_score"] == 0.95

    # 6. Compare v1.0.0 vs v2.0.0
    cmp_resp = await client.get(
        f"/api/v1/eval/runs/compare?run_ids={run_v1_data['id']},{run_v2_data['id']}",
        headers=headers_a,
    )
    assert cmp_resp.status_code == 200
    compared = cmp_resp.json()["runs"]
    assert len(compared) == 2
    assert [r["release_version"] for r in compared] == ["v1.0.0", "v2.0.0"]

    # 7. Verify Observability Metrics Overview (1 live + 4 eval traces = 5 total)
    metrics_resp = await client.get(
        f"/api/v1/observability/metrics/overview?agent_id={agent_id}", headers=headers_a
    )
    assert metrics_resp.status_code == 200
    metrics = metrics_resp.json()
    assert metrics["total_traces"] == 5
    assert metrics["error_count"] == 0
    assert metrics["total_tokens"] == 5 * 40
    assert metrics["p95_latency_ms"] >= metrics["p50_latency_ms"]

    # 8. Multi-tenant isolation check
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={"email": "eval_b@example.com", "password": "secret123", "display_name": "Bob"},
    )
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    assert (
        await client.get(f"/api/v1/eval/runs/{run_v2_data['id']}", headers=headers_b)
    ).status_code == 404
    assert (await client.get("/api/v1/observability/metrics/overview", headers=headers_b)).json()[
        "total_traces"
    ] == 0
