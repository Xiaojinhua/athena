"""HTTP routes for Knowledge Base management, document upload, and retrieval debug."""

from fastapi import APIRouter

router = APIRouter(prefix="/knowledge-bases", tags=["assets:knowledge"])


@router.get("/ping")
async def knowledge_ping() -> dict[str, str]:
    """Placeholder endpoint confirming knowledge router is mounted."""
    return {"module": "assets.knowledge", "status": "ready"}
