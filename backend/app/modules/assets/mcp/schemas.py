"""Pydantic schemas for Remote MCP Server registration and tool sync."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MCPServerCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    transport: str = Field(default="streamable_http", pattern=r"^(streamable_http|sse)$")
    endpoint_url: str = Field(min_length=1, max_length=512)
    auth_headers: dict[str, str] = Field(default_factory=dict)
    timeout_ms: int = Field(default=15_000, ge=500, le=120_000)


class MCPServerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    transport: str
    endpoint_url: str
    cached_tools: list[dict[str, Any]]
    timeout_ms: int
    is_enabled: bool
    last_synced_at: datetime | None
    created_at: datetime
