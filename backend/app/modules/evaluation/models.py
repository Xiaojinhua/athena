"""ORM models for Evaluation Datasets, Cases, Runs, and per-case Results."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class EvalDataset(Base):
    """Tenant-scoped collection of evaluation test cases."""

    __tablename__ = "eval_datasets"
    __table_args__ = (Index("ix_eval_datasets_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class EvalCase(Base):
    """Single evaluation test case, optionally imported from a production Trace."""

    __tablename__ = "eval_cases"
    __table_args__ = (Index("ix_eval_cases_tenant_dataset", "tenant_id", "dataset_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    dataset_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("eval_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    input_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    expected_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_tools: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_trace_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class EvalRun(Base):
    """Batch evaluation execution of a Dataset against an Agent Release or Draft."""

    __tablename__ = "eval_runs"
    __table_args__ = (Index("ix_eval_runs_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    dataset_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("eval_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    release_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    release_version: Mapped[str] = mapped_column(String(64), nullable=False, default="draft")
    evaluator_configs: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    summary_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvalRunResult(Base):
    """Per-case actual output, latency, tokens, and evaluator scores for an EvalRun."""

    __tablename__ = "eval_run_results"
    __table_args__ = (Index("ix_eval_run_results_tenant_run", "tenant_id", "run_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("eval_cases.id", ondelete="CASCADE"), nullable=False
    )
    trace_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    actual_output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    invoked_tools: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    scores: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
