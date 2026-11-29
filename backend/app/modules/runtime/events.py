"""Structured SSE event schemas emitted by the ReAct Runtime."""

from typing import Any, Literal

from pydantic import BaseModel


class RuntimeEvent(BaseModel):
    """Unified SSE event payload pushed to clients during streaming execution."""

    event: Literal[
        "meta",
        "step_start",
        "thinking",
        "tool_call_start",
        "tool_call_result",
        "token",
        "done",
        "error",
    ]
    data: dict[str, Any]
