"""HTTP routes for MCP server registration and tool discovery sync."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.assets.mcp import service
from app.modules.assets.mcp.client import RemoteMCPClient
from app.modules.assets.mcp.schemas import MCPServerCreateRequest, MCPServerResponse
from app.modules.auth.deps import get_current_tenant

router = APIRouter(prefix="/mcp-servers", tags=["assets:mcp"])


def get_mcp_client() -> RemoteMCPClient:
    """FastAPI dependency returning a RemoteMCPClient (overridable in tests)."""
    return RemoteMCPClient()


@router.get("/ping")
async def mcp_ping() -> dict[str, str]:
    """Health ping confirming MCP router is mounted."""
    return {"module": "assets.mcp", "status": "ready"}


@router.post("", response_model=MCPServerResponse, status_code=status.HTTP_201_CREATED)
async def create_mcp_server(
    payload: MCPServerCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> MCPServerResponse:
    server = await service.create_mcp_server(db, tenant, payload)
    return MCPServerResponse.model_validate(server)


@router.get("", response_model=list[MCPServerResponse])
async def list_mcp_servers(
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> list[MCPServerResponse]:
    servers = await service.list_mcp_servers(db, tenant)
    return [MCPServerResponse.model_validate(s) for s in servers]


@router.post("/{server_id}/sync", response_model=MCPServerResponse)
async def sync_mcp_server(
    server_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
    mcp_client: RemoteMCPClient = Depends(get_mcp_client),
) -> MCPServerResponse:
    server = await service.sync_mcp_server_tools(db, tenant, server_id, mcp_client)
    return MCPServerResponse.model_validate(server)


@router.delete("/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_mcp_server(
    server_id: UUID,
    tenant: TenantContext = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    await service.delete_mcp_server(db, tenant, server_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
