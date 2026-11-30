"""Integration tests for Agent Studio configuration extensions and runtime variable defaults."""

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


def _make_echo_system_prompt_transport() -> httpx.MockTransport:
    """Echo back the rendered system prompt so tests can verify variables_schema defaults."""

    def handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content.decode("utf-8"))
        messages = body.get("messages") or []
        sys_content = ""
        for msg in messages:
            if msg.get("role") == "system":
                sys_content = str(msg.get("content") or "")
                break
        chunk = {
            "choices": [{"delta": {"content": sys_content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 6},
        }
        sse_body = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
        return httpx.Response(
            status_code=200,
            headers={"content-type": "text/event-stream"},
            content=sse_body.encode("utf-8"),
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

    mock_http_client = httpx.AsyncClient(transport=_make_echo_system_prompt_transport())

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
async def test_provider_agent_crud_and_variable_defaults(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "studio@example.com", "password": "secret123", "display_name": "Studio"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # 1. Create & update model provider
    p_resp = await client.post(
        "/api/v1/model-providers",
        headers=headers,
        json={
            "name": "DeepSeek",
            "provider_type": "openai_compatible",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-initial-key-9999",
            "default_models": ["deepseek-chat"],
        },
    )
    assert p_resp.status_code == 201
    provider_id = p_resp.json()["id"]
    assert p_resp.json()["masked_api_key"] == "sk-i...9999"

    p_patch = await client.patch(
        f"/api/v1/model-providers/{provider_id}",
        headers=headers,
        json={
            "name": "DeepSeek Prod",
            "default_models": ["deepseek-chat", "deepseek-reasoner"],
            "api_key": "",
        },
    )
    assert p_patch.status_code == 200
    assert p_patch.json()["name"] == "DeepSeek Prod"
    assert p_patch.json()["default_models"] == ["deepseek-chat", "deepseek-reasoner"]
    # Empty api_key should leave existing masked key intact
    assert p_patch.json()["masked_api_key"] == "sk-i...9999"

    p_patch_key = await client.patch(
        f"/api/v1/model-providers/{provider_id}",
        headers=headers,
        json={"api_key": "sk-rotated-key-4321"},
    )
    assert p_patch_key.status_code == 200
    assert p_patch_key.json()["masked_api_key"] == "sk-r...4321"

    # 2. Create Agent with extended draft_config fields
    a_resp = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": "Studio Helper",
            "description": "Full featured agent",
            "draft_config": {
                "model_provider_id": provider_id,
                "model_name": "deepseek-chat",
                "temperature": 0.4,
                "top_p": 0.9,
                "max_tokens": 4096,
                "max_steps": 8,
                "system_prompt": "Role={{role}}, Tone={{tone}}",
                "opening_message": "你好，我是你的 AI 助手。",
                "suggested_questions": ["如何开始？"],
                "variables_schema": {
                    "role": {
                        "description": "角色",
                        "default_value": "Athena Architect",
                        "required": True,
                    },
                    "tone": {
                        "description": "语气",
                        "default_value": "concise",
                        "required": False,
                    },
                },
            },
        },
    )
    assert a_resp.status_code == 201
    agent = a_resp.json()
    agent_id = agent["id"]
    assert agent["draft_config"]["top_p"] == 0.9
    assert agent["draft_config"]["opening_message"] == "你好，我是你的 AI 助手。"
    assert agent["draft_config"]["suggested_questions"] == ["如何开始？"]

    # 3. Verify Playground renders default_value from variables_schema and allows override
    pg_default = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/playground",
        headers=headers,
        json={"message": "hello", "stream": False},
    )
    assert pg_default.status_code == 200, pg_default.text
    assert "Role=Athena Architect, Tone=concise" in pg_default.json()["content"]

    pg_override = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/playground",
        headers=headers,
        json={"message": "hello", "variables": {"tone": "friendly", "role": ""}, "stream": False},
    )
    assert pg_override.status_code == 200
    assert "Role=Athena Architect, Tone=friendly" in pg_override.json()["content"]

    # 4. Delete Agent & Provider
    del_agent = await client.delete(f"/api/v1/agents/{agent_id}", headers=headers)
    assert del_agent.status_code == 204
    assert (await client.get(f"/api/v1/agents/{agent_id}", headers=headers)).status_code == 404

    del_provider = await client.delete(f"/api/v1/model-providers/{provider_id}", headers=headers)
    assert del_provider.status_code == 204
    assert (await client.get("/api/v1/model-providers", headers=headers)).json() == []
