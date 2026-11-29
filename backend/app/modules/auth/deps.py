"""FastAPI authentication dependency resolving JWT or API Key into TenantContext."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import decode_access_token, hash_api_key
from app.core.tenant import TenantContext, clear_tenant_context, set_tenant_context
from app.modules.auth.models import ApiKey, User

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_tenant(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db_session),
) -> AsyncIterator[TenantContext]:
    """Authenticate Bearer JWT or ath_ API Key and bind TenantContext for the request."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token.",
        )

    token = credentials.credentials
    ctx: TenantContext

    if token.startswith("ath_"):
        key_hash = hash_api_key(token)
        result = await db.execute(
            select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_active.is_(True))
        )
        api_key = result.scalar_one_or_none()
        if api_key is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked API key.",
            )
        if api_key.expires_at is not None and api_key.expires_at < datetime.now(UTC):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key has expired.",
            )
        api_key.last_used_at = datetime.now(UTC)
        await db.commit()
        ctx = TenantContext(
            tenant_id=api_key.tenant_id,
            user_id=api_key.user_id,
            auth_type="api_key",
        )
    else:
        try:
            payload = decode_access_token(token)
            user_id = UUID(payload["sub"])
            tenant_id = UUID(payload["tid"])
        except (jwt.PyJWTError, KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired access token.",
            ) from exc

        result = await db.execute(
            select(User).where(
                User.id == user_id,
                User.tenant_id == tenant_id,
                User.is_active.is_(True),
            )
        )
        if result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account not found or inactive.",
            )
        ctx = TenantContext(tenant_id=tenant_id, user_id=user_id, auth_type="jwt")

    set_tenant_context(ctx)
    try:
        yield ctx
    finally:
        clear_tenant_context()
