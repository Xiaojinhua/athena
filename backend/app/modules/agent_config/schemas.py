"""Pydantic schemas for Model Providers, Agents, Prompt Versions, and Releases."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ModelProviderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    provider_type: str = Field(default="openai_compatible", max_length=64)
    base_url: str = Field(default="https://api.openai.com/v1", max_length=512)
    api_key: str = Field(min_length=1)
    default_models: list[str] = Field(default_factory=list)
    rate_limit_rpm: int = Field(default=600, ge=1)
    rate_limit_tpm: int = Field(default=200_000, ge=1)


class ModelProviderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    provider_type: str | None = Field(default=None, max_length=64)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = None
    default_models: list[str] | None = None
    rate_limit_rpm: int | None = Field(default=None, ge=1)
    rate_limit_tpm: int | None = Field(default=None, ge=1)


class ModelProviderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    provider_type: str
    base_url: str
    masked_api_key: str
    default_models: list[str]
    rate_limit_rpm: int
    rate_limit_tpm: int
    is_active: bool
    created_at: datetime


class AgentDraftConfig(BaseModel):
    model_provider_id: UUID | None = None
    model_name: str = "gpt-4o-mini"
    fallback_models: list[dict[str, Any]] = Field(default_factory=list)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=1, le=128_000)
    max_steps: int = Field(default=12, ge=1, le=50)
    engine_name: str = "native_react"
    system_prompt: str = "You are a helpful AI assistant."
    opening_message: str = ""
    suggested_questions: list[str] = Field(default_factory=list)
    variables_schema: dict[str, Any] = Field(default_factory=dict)
    skill_ids: list[UUID] = Field(default_factory=list)
    knowledge_base_ids: list[UUID] = Field(default_factory=list)
    mcp_server_ids: list[UUID] = Field(default_factory=list)


class AgentCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    draft_config: AgentDraftConfig = Field(default_factory=AgentDraftConfig)


class AgentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    draft_config: AgentDraftConfig | None = None


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    draft_config: dict[str, Any]
    active_release_id: UUID | None
    status: str
    created_at: datetime
    updated_at: datetime


class PromptVersionCreateRequest(BaseModel):
    system_prompt: str = Field(min_length=1)
    variables_schema: dict[str, Any] = Field(default_factory=dict)
    commit_message: str = Field(default="", max_length=255)


class PromptVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: UUID
    version_num: int
    system_prompt: str
    variables_schema: dict[str, Any]
    commit_message: str
    created_by: UUID
    created_at: datetime


class ReleaseCreateRequest(BaseModel):
    release_version: str = Field(min_length=1, max_length=64)
    prompt_version_id: UUID | None = None


class ReleaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: UUID
    release_version: str
    snapshot: dict[str, Any]
    is_active: bool
    published_by: UUID
    published_at: datetime
