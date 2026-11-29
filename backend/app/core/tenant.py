"""Tenant isolation context propagated across every request and async task."""

from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Immutable tenant/user identity bound to the current execution scope.

    In V1, each registered user maps 1:1 to a default personal tenant_id.
    In V2, this context extends seamlessly to Organization/Workspace and RBAC roles.
    """

    tenant_id: UUID
    user_id: UUID
    auth_type: str = "jwt"  # "jwt" | "api_key"


_tenant_ctx: ContextVar[TenantContext | None] = ContextVar("athena_tenant_ctx", default=None)


def set_tenant_context(ctx: TenantContext) -> None:
    """Bind TenantContext to the current asyncio task."""
    _tenant_ctx.set(ctx)


def get_tenant_context() -> TenantContext:
    """Return the active TenantContext or raise if unauthenticated."""
    ctx = _tenant_ctx.get()
    if ctx is None:
        raise RuntimeError("TenantContext is not set in the current execution scope.")
    return ctx


def clear_tenant_context() -> None:
    """Clear TenantContext after request or worker task completion."""
    _tenant_ctx.set(None)
