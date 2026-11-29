"""HTTP routes for MCP server registration and tool discovery sync."""

from fastapi import APIRouter

router = APIRouter(prefix="/mcp-servers", tags=["assets:mcp"])


@router.get("/ping")
async def mcp_ping() -> dict[str, str]:
    """Placeholder endpoint confirming MCP router is mounted."""
    return {"module": "assets.mcp", "status": "ready"}
