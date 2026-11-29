"""Pydantic schemas for observability trace and span queries."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TraceSpanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    trace_id: UUID
    parent_span_id: UUID | None
    span_type: str
    name: str
    status: str
    latency_ms: int
    attributes: dict[str, Any]
    input_data: dict[str, Any]
    output_data: dict[str, Any]
    started_at: datetime
    ended_at: datetime


class TraceSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: UUID
    release_id: UUID | None
    session_id: UUID | None
    source: str
    status: str
    ttft_ms: int | None
    total_latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    input_preview: str
    output_preview: str
    error_message: str | None
    created_at: datetime


class TraceDetailResponse(TraceSummaryResponse):
    spans: list[TraceSpanResponse]


class MetricsOverviewResponse(BaseModel):
    total_traces: int
    error_count: int
    error_rate: float
    avg_ttft_ms: float | None
    p50_latency_ms: int
    p95_latency_ms: int
    p99_latency_ms: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
