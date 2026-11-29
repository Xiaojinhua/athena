"""MCP Server registry CRUD, encrypted auth handling, and tool discovery sync."""

import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret, encrypt_secret
from app.core.tenant import TenantContext
from app.modules.assets.mcp.client import MCPClientError, RemoteMCPClient
from app.modules.assets.mcp.models import MCPServer
from app.modules.assets.mcp.schemas import MCPServerCreateRequest


def decrypt_mcp_headers(server: MCPServer) -> dict[str, str]:
    """Decrypt stored auth headers for an MCP server."""
    if not server.encrypted_auth_config:
        return {}
    raw = decrypt_secret(server.encrypted_auth_config)
    parsed = json.loads(raw)
    return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}


async def create_mcp_server(
    db: AsyncSession, tenant: TenantContext, payload: MCPServerCreateRequest
) -> MCPServer:
    encrypted = encrypt_secret(json.dumps(payload.auth_headers)) if payload.auth_headers else None
    server = MCPServer(
        tenant_id=tenant.tenant_id,
        name=payload.name.strip(),
        transport=payload.transport,
        endpoint_url=payload.endpoint_url.strip(),
        encrypted_auth_config=encrypted,
        timeout_ms=payload.timeout_ms,
    )
    db.add(server)
    await db.commit()
    await db.refresh(server)
    return server


async def list_mcp_servers(db: AsyncSession, tenant: TenantContext) -> list[MCPServer]:
    result = await db.execute(
        select(MCPServer)
        .where(MCPServer.tenant_id == tenant.tenant_id)
        .order_by(MCPServer.created_at.desc())
    )
    return list(result.scalars().all())


async def get_mcp_server(db: AsyncSession, tenant: TenantContext, server_id: UUID) -> MCPServer:
    result = await db.execute(
        select(MCPServer).where(MCPServer.id == server_id, MCPServer.tenant_id == tenant.tenant_id)
    )
    server = result.scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="MCP server not found.")
    return server


async def get_mcp_servers_by_ids(
    db: AsyncSession, tenant: TenantContext, server_ids: list[UUID]
) -> list[MCPServer]:
    if not server_ids:
        return []
    result = await db.execute(
        select(MCPServer).where(
            MCPServer.tenant_id == tenant.tenant_id,
            MCPServer.id.in_(server_ids),
            MCPServer.is_enabled.is_(True),
        )
    )
    return list(result.scalars().all())


async def sync_mcp_server_tools(
    db: AsyncSession,
    tenant: TenantContext,
    server_id: UUID,
    mcp_client: RemoteMCPClient,
) -> MCPServer:
    """Query remote MCP server `tools/list` and refresh cached_tools."""
    server = await get_mcp_server(db, tenant, server_id)
    headers = decrypt_mcp_headers(server)
    try:
        tools = await mcp_client.list_tools(
            endpoint_url=server.endpoint_url,
            headers=headers,
            timeout_seconds=server.timeout_ms / 1000.0,
        )
    except (MCPClientError, Exception) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to sync MCP server '{server.name}': {exc}",
        ) from exc

    server.cached_tools = tools
    server.last_synced_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(server)
    return server


async def delete_mcp_server(db: AsyncSession, tenant: TenantContext, server_id: UUID) -> None:
    server = await get_mcp_server(db, tenant, server_id)
    await db.delete(server)
    await db.commit()
