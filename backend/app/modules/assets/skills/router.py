"""HTTP routes for Skill CRUD and version management."""

from fastapi import APIRouter

router = APIRouter(prefix="/skills", tags=["assets:skills"])


@router.get("/ping")
async def skills_ping() -> dict[str, str]:
    """Placeholder endpoint confirming skills router is mounted."""
    return {"module": "assets.skills", "status": "ready"}
