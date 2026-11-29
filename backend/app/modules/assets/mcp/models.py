"""ORM model for tenant-scoped Remote MCP Servers and cached tool schemas."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class MCPServer(Base):
    """Registered Remote MCP Server (Streamable HTTP / SSE) with encrypted credentials."""

    __tablename__ = "mcp_servers"
    __table_args__ = (Index("ix_mcp_servers_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    transport: Mapped[str] = mapped_column(String(32), nullable=False, default="streamable_http")
    endpoint_url: Mapped[str] = mapped_column(String(512), nullable=False)
    encrypted_auth_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    cached_tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=15_000)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
