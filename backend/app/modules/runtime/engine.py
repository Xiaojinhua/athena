"""Pluggable AgentEngine abstraction isolating execution frameworks from the platform.

All platform capabilities (TenantContext, ReleaseSnapshot, ModelGateway, ToolGateway,
MemoryStore, ContextManager, Observability Tracer) remain framework-agnostic.
Concrete engines (e.g. NativeReActEngine, AgentScopeEngine, LangGraphEngine) implement
the AgentEngine Protocol and can be switched per deployment or per agent config.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from app.core.tenant import TenantContext
from app.modules.runtime.events import RuntimeEvent
from app.modules.runtime.memory import ContextPolicy


@dataclass(slots=True)
class AgentRunRequest:
    """Framework-agnostic execution input passed into any AgentEngine."""

    tenant: TenantContext
    agent_id: UUID
    session_id: UUID
    trace_id: UUID
    user_input: str
    release_snapshot: dict[str, Any]
    variables: dict[str, Any] = field(default_factory=dict)
    max_steps: int = 12
    timeout_seconds: int = 120
    context_policy: ContextPolicy = field(default_factory=ContextPolicy)
    stream: bool = True


class AgentEngine(Protocol):
    """Abstract execution engine interface for Athena Runtime.

    Implementations must be stateless across requests so any API worker pod can
    serve any tenant turn safely under high concurrency.
    """

    engine_name: str

    def run_stream(self, request: AgentRunRequest) -> AsyncIterator[RuntimeEvent]:
        """Execute one agent turn and yield unified SSE RuntimeEvents."""
        ...


class EngineRegistry:
    """Registry for looking up and hot-swapping AgentEngine implementations."""

    def __init__(self) -> None:
        self._engines: dict[str, AgentEngine] = {}

    def register(self, engine: AgentEngine) -> None:
        """Register a concrete AgentEngine under its unique engine_name."""
        self._engines[engine.engine_name] = engine

    def get(self, engine_name: str) -> AgentEngine:
        """Return a registered engine or raise KeyError if unknown."""
        if engine_name not in self._engines:
            available = ", ".join(sorted(self._engines)) or "<none>"
            raise KeyError(f"Unknown AgentEngine '{engine_name}'. Registered: {available}")
        return self._engines[engine_name]

    def list_names(self) -> list[str]:
        """List all registered engine names."""
        return sorted(self._engines)


engine_registry = EngineRegistry()
