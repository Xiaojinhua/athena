"""Pydantic schemas for Evaluation datasets, cases, runs, and version comparison."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EvalDatasetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = ""


class EvalDatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    created_at: datetime


class EvalCaseCreateRequest(BaseModel):
    input_data: dict[str, Any] | None = None
    expected_output: str | None = None
    expected_tools: list[str] = Field(default_factory=list)
    source_trace_id: UUID | None = None
    tags: list[str] = Field(default_factory=list)


class EvalCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    input_data: dict[str, Any]
    expected_output: str | None
    expected_tools: list[str]
    source_trace_id: UUID | None
    tags: list[str]
    created_at: datetime


class EvaluatorConfig(BaseModel):
    type: str  # exact_match | contains | json_valid | tool_hit | latency_lt_ms | llm_judge
    params: dict[str, Any] = Field(default_factory=dict)


class EvalRunCreateRequest(BaseModel):
    dataset_id: UUID
    agent_id: UUID
    release_id: UUID | None = None
    use_draft: bool = False
    evaluators: list[EvaluatorConfig] = Field(
        default_factory=lambda: [EvaluatorConfig(type="contains")]
    )
    max_concurrency: int = Field(default=5, ge=1, le=20)


class EvalRunResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    trace_id: UUID | None
    actual_output: str
    invoked_tools: list[str]
    scores: dict[str, Any]
    latency_ms: int
    total_tokens: int
    error: str | None


class EvalRunSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    agent_id: UUID
    release_id: UUID | None
    release_version: str
    status: str
    summary_metrics: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None


class EvalRunDetailResponse(EvalRunSummaryResponse):
    results: list[EvalRunResultResponse]


class EvalCompareItem(BaseModel):
    run_id: UUID
    agent_id: UUID
    release_version: str
    status: str
    summary_metrics: dict[str, Any]


class EvalCompareResponse(BaseModel):
    runs: list[EvalCompareItem]
