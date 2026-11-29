"""Smoke test verifying FastAPI application wiring and health endpoint."""

from fastapi.testclient import TestClient

from app.main import app


def test_healthz() -> None:
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_module_routers_mounted() -> None:
    client = TestClient(app)
    for path in (
        "/api/v1/auth/ping",
        "/api/v1/agents/ping",
        "/api/v1/assets/skills/ping",
        "/api/v1/assets/knowledge-bases/ping",
        "/api/v1/assets/mcp-servers/ping",
        "/api/v1/runtime/ping",
        "/api/v1/eval/ping",
        "/api/v1/observability/ping",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed for {path}: {resp.text}"
        assert resp.json()["status"] == "ready"
