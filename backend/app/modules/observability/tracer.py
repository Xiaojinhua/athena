"""Non-blocking Trace/Span collector with DB persistence."""

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.observability.models import Trace, TraceSpan
from app.modules.observability.pii import redact_pii


@dataclass(slots=True)
class RecordedSpan:
    """In-memory span buffer accumulated during one agent turn."""

    span_type: str
    name: str
    started_at: datetime
    ended_at: datetime
    latency_ms: int
    status: str = "ok"
    parent_span_id: UUID | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    input_data: dict[str, Any] = field(default_factory=dict)
    output_data: dict[str, Any] = field(default_factory=dict)
    id: UUID = field(default_factory=uuid4)


class TraceCollector:
    """Collects spans and usage metrics during a turn and persists them cleanly."""

    def __init__(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        trace_id: UUID,
        session_id: UUID | None = None,
        release_id: UUID | None = None,
        source: str = "api",
        input_preview: str = "",
    ) -> None:
        self.tenant = tenant
        self.agent_id = agent_id
        self.trace_id = trace_id
        self.session_id = session_id
        self.release_id = release_id
        self.source = source
        self.input_preview = input_preview[:500]
        self.output_preview = ""
        self.status = "ok"
        self.error_message: str | None = None
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.ttft_ms: int | None = None
        self._start_perf = time.perf_counter()
        self.spans: list[RecordedSpan] = []

    def mark_first_token(self) -> None:
        """Record Time-To-First-Token once when the first token arrives."""
        if self.ttft_ms is None:
            self.ttft_ms = int((time.perf_counter() - self._start_perf) * 1000)

    def add_usage(self, prompt_tokens: int = 0, completion_tokens: int = 0) -> None:
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens

    def add_span(
        self,
        span_type: str,
        name: str,
        started_at: datetime,
        latency_ms: int,
        status: str = "ok",
        attributes: dict[str, Any] | None = None,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
    ) -> RecordedSpan:
        span = RecordedSpan(
            span_type=span_type,
            name=name,
            started_at=started_at,
            ended_at=datetime.now(UTC),
            latency_ms=latency_ms,
            status=status,
            attributes=attributes or {},
            input_data=input_data or {},
            output_data=output_data or {},
        )
        self.spans.append(span)
        return span

    def total_latency_ms(self) -> int:
        return int((time.perf_counter() - self._start_perf) * 1000)

    async def flush_to_db(self, db: AsyncSession) -> Trace:
        """Persist collected Trace and TraceSpans into PostgreSQL."""
        trace = Trace(
            id=self.trace_id,
            tenant_id=self.tenant.tenant_id,
            agent_id=self.agent_id,
            release_id=self.release_id,
            session_id=self.session_id,
            source=self.source,
            status=self.status,
            ttft_ms=self.ttft_ms,
            total_latency_ms=self.total_latency_ms(),
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            input_preview=redact_pii(self.input_preview),
            output_preview=redact_pii(self.output_preview[:500]),
            error_message=self.error_message,
        )
        db.add(trace)
        await db.flush()

        for s in self.spans:
            db.add(
                TraceSpan(
                    id=s.id,
                    tenant_id=self.tenant.tenant_id,
                    trace_id=self.trace_id,
                    parent_span_id=s.parent_span_id,
                    span_type=s.span_type,
                    name=s.name,
                    status=s.status,
                    latency_ms=s.latency_ms,
                    attributes=s.attributes,
                    input_data=s.input_data,
                    output_data=s.output_data,
                    started_at=s.started_at,
                    ended_at=s.ended_at,
                )
            )
        await db.commit()
        return trace
