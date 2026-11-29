"""HTTP routes for Trace lookup, Span tree inspection, and Metrics overview."""

from fastapi import APIRouter

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/ping")
async def observability_ping() -> dict[str, str]:
    """Placeholder endpoint confirming observability router is mounted."""
    return {"module": "observability", "status": "ready"}
