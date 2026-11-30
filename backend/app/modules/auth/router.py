"""Auth & API Key HTTP routes (V1 simplified login + 1:1 default tenant)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.auth import service
from app.modules.auth.deps import get_current_tenant
from app.modules.auth.schemas import (
    ApiKeyCreateRequest,
    ApiKeyCreateResponse,
    ApiKeyResponse,
    AuthTokenResponse,
    DemoSessionRequest,
    LoginRequest,
    RegisterRequest,
    UserProfile,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/ping")
async def auth_ping() -> dict[str, str]:
    """Health ping confirming auth router is mounted."""
    return {"module": "auth", "status": "ready"}


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    return await service.register_user(db, payload)


@router.post("/login", response_model=AuthTokenResponse)
async def login(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    return await service.login_user(db, payload)


@router.post("/demo-session", response_model=AuthTokenResponse)
async def demo_session(
    payload: DemoSessionRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    """Issue a guest workspace JWT when demo mode is enabled on the server."""
    if not get_settings().enable_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo mode is disabled by server configuration.",
        )
    return await service.provision_demo_session(db, payload or DemoSessionRequest())


@router.get("/me", response_model=UserProfile)
async def me(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> UserProfile:
    return await service.get_user_profile(db, tenant)


@router.get("/api-keys", response_model=list[ApiKeyResponse])
async def list_keys(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[ApiKeyResponse]:
    keys = await service.list_api_keys(db, tenant)
    return [ApiKeyResponse.model_validate(k) for k in keys]


@router.post("/api-keys", response_model=ApiKeyCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_key(
    payload: ApiKeyCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> ApiKeyCreateResponse:
    return await service.create_api_key(db, tenant, payload)


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_key(
    key_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    await service.revoke_api_key(db, tenant, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
