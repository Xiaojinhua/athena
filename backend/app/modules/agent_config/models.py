"""ORM models for model_providers, agents, agent_prompt_versions, and agent_releases."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class ModelProvider(Base):
    """Tenant-scoped LLM provider credentials and rate-limit policy."""

    __tablename__ = "model_providers"
    __table_args__ = (Index("ix_model_providers_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="openai_compatible"
    )
    base_url: Mapped[str] = mapped_column(
        String(512), nullable=False, default="https://api.openai.com/v1"
    )
    encrypted_api_key: Mapped[str] = mapped_column(Text, nullable=False)
    masked_api_key: Mapped[str] = mapped_column(String(32), nullable=False)
    default_models: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, nullable=False, default=600)
    rate_limit_tpm: Mapped[int] = mapped_column(Integer, nullable=False, default=200_000)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class Agent(Base):
    """Agent definition with mutable draft_config and pointer to active Release."""

    __tablename__ = "agents"
    __table_args__ = (Index("ix_agents_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    draft_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    active_release_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AgentPromptVersion(Base):
    """Immutable versioned system prompt history for an Agent."""

    __tablename__ = "agent_prompt_versions"
    __table_args__ = (
        Index("ix_prompt_versions_tenant_agent", "tenant_id", "agent_id", "version_num"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    agent_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_num: Mapped[int] = mapped_column(Integer, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    variables_schema: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    commit_message: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentRelease(Base):
    """Immutable published release snapshot consumed by Runtime."""

    __tablename__ = "agent_releases"
    __table_args__ = (
        Index("ix_agent_releases_tenant_agent", "tenant_id", "agent_id", "published_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    agent_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    release_version: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    published_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
