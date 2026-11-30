"""Tests for URL ?demo=1 guest experience session, built-in mock gateway, and isolation."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import Base, get_db_session
from app.main import create_app
from app.modules.agent_config import models as _agent_config_models  # noqa: F401
from app.modules.assets.knowledge import models as _knowledge_models  # noqa: F401
from app.modules.assets.mcp import models as _mcp_models  # noqa: F401
from app.modules.assets.skills import models as _skills_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.observability import models as _obs_models  # noqa: F401
from app.modules.runtime import models as _runtime_models  # noqa: F401


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db_session] = override_get_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    await engine.dispose()


@pytest.mark.asyncio
async def test_demo_session_provisions_assets_and_runs_playground(client: AsyncClient) -> None:
    # 1. Provision demo workspace for guest client_id_1
    resp1 = await client.post("/api/v1/auth/demo-session", json={"client_id": "guest_alpha_01"})
    assert resp1.status_code == 200, resp1.text
    token1 = resp1.json()["access_token"]
    headers1 = {"Authorization": f"Bearer {token1}"}

    # Verify seeded provider, skill, knowledge base, and agent
    providers = (await client.get("/api/v1/model-providers", headers=headers1)).json()
    assert len(providers) == 1
    assert providers[0]["provider_type"] == "demo_mock"

    skills = (await client.get("/api/v1/assets/skills", headers=headers1)).json()
    assert len(skills) == 1
    assert skills[0]["slug"] == "incident-triage"

    kbs = (await client.get("/api/v1/assets/knowledge-bases", headers=headers1)).json()
    assert len(kbs) == 1

    agents = (await client.get("/api/v1/agents", headers=headers1)).json()
    assert len(agents) == 1
    agent_id = agents[0]["id"]

    # 2. Run Playground SSE turn using built-in demo_mock gateway (no external API key needed)
    sse_resp = await client.post(
        f"/api/v1/runtime/agents/{agent_id}/playground",
        headers=headers1,
        json={"message": "Athena 的多租户隔离是如何设计的？", "stream": True},
    )
    assert sse_resp.status_code == 200, sse_resp.text
    body = sse_resp.text
    assert "event: tool_call_start" in body
    assert "search_knowledge" in body
    assert "event: tool_call_result" in body
    assert "event: token" in body
    assert "event: done" in body

    # 3. Calling demo-session again with same client_id resumes existing workspace
    resp1_again = await client.post(
        "/api/v1/auth/demo-session", json={"client_id": "guest_alpha_01"}
    )
    assert resp1_again.status_code == 200
    assert resp1_again.json()["user"]["tenant_id"] == resp1.json()["user"]["tenant_id"]

    # 4. Different client_id gets isolated tenant workspace
    resp2 = await client.post("/api/v1/auth/demo-session", json={"client_id": "guest_beta_02"})
    assert resp2.status_code == 200
    assert resp2.json()["user"]["tenant_id"] != resp1.json()["user"]["tenant_id"]
    headers2 = {"Authorization": f"Bearer {resp2.json()['access_token']}"}
    assert (await client.get(f"/api/v1/agents/{agent_id}", headers=headers2)).status_code == 404


@pytest.mark.asyncio
async def test_demo_session_respects_server_disable_flag(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "enable_demo_mode", False)
    resp = await client.post("/api/v1/auth/demo-session", json={"client_id": "blocked_guest"})
    assert resp.status_code == 403
