"""HTTP routes for Agent configuration, Prompt versions, Model providers, and Releases."""

from fastapi import APIRouter

router = APIRouter(prefix="/agents", tags=["agent_config"])


@router.get("/ping")
async def agent_config_ping() -> dict[str, str]:
    """Placeholder endpoint confirming agent_config router is mounted."""
    return {"module": "agent_config", "status": "ready"}
