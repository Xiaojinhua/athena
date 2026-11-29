"""Context management and short/long-term memory abstractions for Agent Runtime.

Separates two distinct concerns:
- MemoryStore: durable source of truth (short-term session history + long-term cross-session facts).
- ContextManager: inference-time window shaping (token budgeting, tool-output truncation,
  pair-preserving message splitting, and structured summary compaction).
"""

from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from app.core.tenant import TenantContext


@dataclass(slots=True)
class ContextPolicy:
    """Inference-time context window budget and compaction thresholds."""

    context_window_tokens: int = 128_000
    trigger_ratio: float = 0.75
    reserve_ratio: float = 0.25
    max_tool_result_chars: int = 16_000
    preserve_tool_call_pairs: bool = True


@dataclass(slots=True)
class MemoryRecallResult:
    """Retrieved long-term memory items injected into the current turn."""

    items: list[dict[str, Any]] = field(default_factory=list)
    source: str = "pgvector"


class MemoryStore(Protocol):
    """Pluggable storage interface for short-term and long-term agent memory.

    V1 defaults to PostgreSQL + Redis; future adapters can plug in Mem0, ReMe, or Qdrant
    without modifying the ReAct loop or control plane.
    """

    async def load_short_term(
        self,
        tenant: TenantContext,
        session_id: UUID,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Load recent chronological messages for the given session."""
        ...

    async def append_short_term(
        self,
        tenant: TenantContext,
        session_id: UUID,
        messages: list[dict[str, Any]],
    ) -> None:
        """Persist newly produced turn messages to short-term session history."""
        ...

    async def recall_long_term(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        query: str,
        user_scope: str | None = None,
        limit: int = 5,
    ) -> MemoryRecallResult:
        """Retrieve relevant cross-session long-term memories for the current turn."""
        ...

    async def record_long_term(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        session_id: UUID,
        messages: list[dict[str, Any]],
        user_scope: str | None = None,
    ) -> None:
        """Asynchronously extract or enqueue durable facts into long-term memory."""
        ...


class ContextManager(Protocol):
    """Builds and compacts the exact message list sent to the LLM on each step."""

    async def prepare_context(
        self,
        system_prompt: str,
        history: list[dict[str, Any]],
        recalled_memory: MemoryRecallResult | None,
        policy: ContextPolicy,
    ) -> list[dict[str, Any]]:
        """Assemble system prompt, long-term memory, and compacted history within budget."""
        ...

    def truncate_tool_output(self, content: str, policy: ContextPolicy) -> str:
        """Cap oversized tool outputs to avoid sudden context window exhaustion."""
        ...
