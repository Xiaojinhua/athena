"""Auth & API Key HTTP routes (V1 simplified login + 1:1 default tenant)."""

from fastapi import APIRouter

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/ping")
async def auth_ping() -> dict[str, str]:
    """Placeholder endpoint confirming auth router is mounted."""
    return {"module": "auth", "status": "ready"}
