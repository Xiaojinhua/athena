"""Business logic for user registration, login, and API key management."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    generate_api_key,
    hash_password,
    verify_password,
)
from app.core.tenant import TenantContext
from app.modules.auth.models import ApiKey, Tenant, User
from app.modules.auth.schemas import (
    ApiKeyCreateRequest,
    ApiKeyCreateResponse,
    AuthTokenResponse,
    LoginRequest,
    RegisterRequest,
    UserProfile,
)


async def register_user(db: AsyncSession, payload: RegisterRequest) -> AuthTokenResponse:
    """Register a user and provision a 1:1 personal tenant workspace."""
    email = payload.email.strip().lower()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        )

    tenant = Tenant(name=f"{payload.display_name}'s Workspace")
    db.add(tenant)
    await db.flush()

    user = User(
        tenant_id=tenant.id,
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id)
    return AuthTokenResponse(access_token=token, user=UserProfile.model_validate(user))


async def login_user(db: AsyncSession, payload: LoginRequest) -> AuthTokenResponse:
    """Authenticate an existing user and return a signed JWT."""
    email = payload.email.strip().lower()
    result = await db.execute(select(User).where(User.email == email, User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id)
    return AuthTokenResponse(access_token=token, user=UserProfile.model_validate(user))


async def get_user_profile(db: AsyncSession, tenant: TenantContext) -> UserProfile:
    """Fetch the authenticated user's profile strictly within their tenant."""
    result = await db.execute(
        select(User).where(User.id == tenant.user_id, User.tenant_id == tenant.tenant_id)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return UserProfile.model_validate(user)


async def list_api_keys(db: AsyncSession, tenant: TenantContext) -> list[ApiKey]:
    """List all active API keys belonging to the current tenant."""
    result = await db.execute(
        select(ApiKey)
        .where(ApiKey.tenant_id == tenant.tenant_id, ApiKey.is_active.is_(True))
        .order_by(ApiKey.created_at.desc())
    )
    return list(result.scalars().all())


async def create_api_key(
    db: AsyncSession,
    tenant: TenantContext,
    payload: ApiKeyCreateRequest,
) -> ApiKeyCreateResponse:
    """Create a new tenant-scoped API key and return its plaintext value once."""
    plaintext, prefix, key_hash = generate_api_key()
    api_key = ApiKey(
        tenant_id=tenant.tenant_id,
        user_id=tenant.user_id,
        name=payload.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        scopes=payload.scopes,
    )
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)
    return ApiKeyCreateResponse(
        id=api_key.id,
        name=api_key.name,
        key_prefix=api_key.key_prefix,
        scopes=api_key.scopes,
        is_active=api_key.is_active,
        last_used_at=api_key.last_used_at,
        created_at=api_key.created_at,
        plaintext_key=plaintext,
    )


async def revoke_api_key(db: AsyncSession, tenant: TenantContext, key_id: UUID) -> None:
    """Revoke an API key belonging to the current tenant."""
    result = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.tenant_id == tenant.tenant_id)
    )
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")
    api_key.is_active = False
    await db.commit()
