"""HTTP routes for Evaluation datasets, cases, batch runs, and comparisons."""

from fastapi import APIRouter

router = APIRouter(prefix="/eval", tags=["evaluation"])


@router.get("/ping")
async def evaluation_ping() -> dict[str, str]:
    """Placeholder endpoint confirming evaluation router is mounted."""
    return {"module": "evaluation", "status": "ready"}
