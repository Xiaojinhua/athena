"""Context management and short/long-term memory abstractions + V1 implementations.

Separates two distinct concerns:
- MemoryStore: durable source of truth (short-term session history + long-term cross-session facts).
- ContextManager: inference-time window shaping (token budgeting, tool-output truncation,
  pair-preserving message splitting, and structured summary compaction).
"""

from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.runtime.models import SessionMessage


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
    """Pluggable storage interface for short-term and long-term agent memory."""

    async def load_short_term(
        self,
        tenant: TenantContext,
        session_id: UUID,
        limit: int = 50,
    ) -> list[dict[str, Any]]: ...

    async def append_short_term(
        self,
        tenant: TenantContext,
        session_id: UUID,
        messages: list[dict[str, Any]],
        trace_id: UUID | None = None,
    ) -> None: ...

    async def recall_long_term(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        query: str,
        user_scope: str | None = None,
        limit: int = 5,
    ) -> MemoryRecallResult: ...

    async def record_long_term(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        session_id: UUID,
        messages: list[dict[str, Any]],
        user_scope: str | None = None,
    ) -> None: ...


class ContextManager(Protocol):
    """Builds and compacts the exact message list sent to the LLM on each step."""

    async def prepare_context(
        self,
        system_prompt: str,
        history: list[dict[str, Any]],
        recalled_memory: MemoryRecallResult | None,
        policy: ContextPolicy,
    ) -> list[dict[str, Any]]: ...

    def truncate_tool_output(self, content: str, policy: ContextPolicy) -> str: ...


class DatabaseMemoryStore:
    """V1 PostgreSQL-backed short-term session memory (long-term recall stubbed for Phase 2)."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def load_short_term(
        self,
        tenant: TenantContext,
        session_id: UUID,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        result = await self._db.execute(
            select(SessionMessage)
            .where(
                SessionMessage.tenant_id == tenant.tenant_id,
                SessionMessage.session_id == session_id,
            )
            .order_by(SessionMessage.created_at.desc())
            .limit(limit)
        )
        rows = list(reversed(result.scalars().all()))
        messages: list[dict[str, Any]] = []
        for row in rows:
            msg: dict[str, Any] = {"role": row.role, "content": row.content}
            if row.tool_calls:
                msg["tool_calls"] = row.tool_calls
            if row.tool_call_id:
                msg["tool_call_id"] = row.tool_call_id
            messages.append(msg)
        return messages

    async def append_short_term(
        self,
        tenant: TenantContext,
        session_id: UUID,
        messages: list[dict[str, Any]],
        trace_id: UUID | None = None,
    ) -> None:
        for msg in messages:
            self._db.add(
                SessionMessage(
                    tenant_id=tenant.tenant_id,
                    session_id=session_id,
                    trace_id=trace_id,
                    role=str(msg.get("role", "assistant")),
                    content=str(msg.get("content") or ""),
                    tool_calls=msg.get("tool_calls"),
                    tool_call_id=msg.get("tool_call_id"),
                )
            )
        await self._db.commit()

    async def recall_long_term(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        query: str,
        user_scope: str | None = None,
        limit: int = 5,
    ) -> MemoryRecallResult:
        return MemoryRecallResult(items=[], source="pgvector")

    async def record_long_term(
        self,
        tenant: TenantContext,
        agent_id: UUID,
        session_id: UUID,
        messages: list[dict[str, Any]],
        user_scope: str | None = None,
    ) -> None:
        return None


class DefaultContextManager:
    """V1 ContextManager with token estimation, tool-output truncation, and pair-safe trimming."""

    @staticmethod
    def _estimate_tokens(messages: list[dict[str, Any]]) -> int:
        # Fast heuristic (~4 chars per token) suitable for pre-call budgeting.
        total_chars = sum(len(str(m.get("content") or "")) + 16 for m in messages)
        return max(1, total_chars // 4)

    def truncate_tool_output(self, content: str, policy: ContextPolicy) -> str:
        if len(content) <= policy.max_tool_result_chars:
            return content
        head = content[: policy.max_tool_result_chars]
        omitted = len(content) - policy.max_tool_result_chars
        return f"{head}\n...[truncated {omitted} chars]"

    async def prepare_context(
        self,
        system_prompt: str,
        history: list[dict[str, Any]],
        recalled_memory: MemoryRecallResult | None,
        policy: ContextPolicy,
    ) -> list[dict[str, Any]]:
        sys_parts = [system_prompt]
        if recalled_memory and recalled_memory.items:
            mem_lines = [f"- {item.get('content', '')}" for item in recalled_memory.items]
            sys_parts.append("Relevant Long-Term Memory:\n" + "\n".join(mem_lines))

        assembled: list[dict[str, Any]] = [{"role": "system", "content": "\n\n".join(sys_parts)}]
        budget = int(policy.context_window_tokens * policy.trigger_ratio)

        # Keep recent messages within budget without splitting tool_calls from tool results
        kept: list[dict[str, Any]] = []
        running_tokens = self._estimate_tokens(assembled)
        idx = len(history) - 1
        while idx >= 0:
            msg = history[idx]
            msg_tokens = self._estimate_tokens([msg])
            if kept and running_tokens + msg_tokens > budget:
                break
            kept.append(msg)
            running_tokens += msg_tokens
            # If we just included a tool result, also pull its preceding assistant tool_call message
            if policy.preserve_tool_call_pairs and msg.get("role") == "tool" and idx > 0:
                prev = history[idx - 1]
                if prev.get("role") == "assistant" and prev.get("tool_calls"):
                    kept.append(prev)
                    running_tokens += self._estimate_tokens([prev])
                    idx -= 2
                    continue
            idx -= 1

        kept.reverse()
        assembled.extend(kept)
        return assembled
