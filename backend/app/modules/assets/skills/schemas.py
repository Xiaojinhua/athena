"""Pydantic schemas for Skill asset management."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SkillCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    slug: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    description: str = Field(min_length=1, max_length=1000)
    instructions_md: str = Field(min_length=1)
    resources: dict[str, Any] = Field(default_factory=dict)


class SkillUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, min_length=1, max_length=1000)
    instructions_md: str | None = Field(default=None, min_length=1)
    resources: dict[str, Any] | None = None
    is_enabled: bool | None = None


class SkillResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str
    instructions_md: str
    resources: dict[str, Any]
    version: int
    is_enabled: bool
    created_at: datetime
    updated_at: datetime
