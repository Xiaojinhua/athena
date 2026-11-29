"""HTTP/SSE routes for Agent Runtime execution and OpenAI-compatible chat."""

from fastapi import APIRouter

router = APIRouter(prefix="/runtime", tags=["runtime"])


@router.get("/ping")
async def runtime_ping() -> dict[str, str]:
    """Placeholder endpoint confirming runtime router is mounted."""
    return {"module": "runtime", "status": "ready"}
