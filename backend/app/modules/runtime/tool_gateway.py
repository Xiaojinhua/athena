"""Tool & MCP Execution Gateway with concurrent dispatch, timeouts, and circuit breaker.

Unifies all three Agent Asset capabilities behind one execution boundary:
- Skills (Progressive Disclosure via built-in `load_skill` tool)
- Knowledge Bases (Hybrid RAG via built-in `search_knowledge` tool)
- Remote MCP Servers (JSON-RPC `tools/call` with per-server timeout & circuit breaker)
"""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.assets.knowledge.rag import retrieve_hybrid
from app.modules.assets.mcp.client import MCPClientError, RemoteMCPClient
from app.modules.assets.mcp.models import MCPServer
from app.modules.assets.mcp.service import decrypt_mcp_headers, get_mcp_servers_by_ids
from app.modules.assets.skills.models import Skill
from app.modules.assets.skills.service import get_skills_by_ids


@dataclass(slots=True)
class ToolCallRequest:
    """Normalized tool invocation requested by the LLM."""

    call_id: str
    tool_name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class ToolExecutionResult:
    """Structured result of executing one tool call."""

    call_id: str
    tool_name: str
    source: str  # "skill" | "rag" | "mcp" | "unknown"
    status: str  # "ok" | "error"
    output: str
    latency_ms: int


class CircuitBreaker:
    """Simple per-endpoint circuit breaker preventing slow/down MCP servers from stalling runs."""

    def __init__(self, failure_threshold: int = 3, recovery_seconds: float = 30.0) -> None:
        self._threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._failures: dict[str, int] = {}
        self._opened_until: dict[str, float] = {}

    def is_open(self, key: str) -> bool:
        until = self._opened_until.get(key)
        if until is None:
            return False
        if time.monotonic() >= until:
            self._opened_until.pop(key, None)
            self._failures[key] = 0
            return False
        return True

    def record_success(self, key: str) -> None:
        self._failures[key] = 0
        self._opened_until.pop(key, None)

    def record_failure(self, key: str) -> None:
        count = self._failures.get(key, 0) + 1
        self._failures[key] = count
        if count >= self._threshold:
            self._opened_until[key] = time.monotonic() + self._recovery_seconds


# Shared circuit breaker across stateless API workers (per-process protection)
default_circuit_breaker = CircuitBreaker()


class ToolGateway:
    """Resolves mounted Agent Assets into OpenAI tool schemas and dispatches tool calls."""

    def __init__(
        self,
        db: AsyncSession,
        tenant: TenantContext,
        skills: list[Skill],
        kb_ids: list[UUID],
        mcp_servers: list[MCPServer],
        mcp_client: RemoteMCPClient | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        default_timeout_seconds: float = 15.0,
    ) -> None:
        self._db = db
        self._tenant = tenant
        self._skills_by_slug: dict[str, Skill] = {s.slug: s for s in skills}
        self._kb_ids = kb_ids
        self._mcp_client = mcp_client or RemoteMCPClient()
        self._breaker = circuit_breaker or default_circuit_breaker
        self._default_timeout = default_timeout_seconds

        # Map exposed tool_name -> (MCPServer, remote_tool_name)
        self._mcp_tool_map: dict[str, tuple[MCPServer, str]] = {}
        self._openai_tools: list[dict[str, Any]] = []
        self._build_tool_schemas(mcp_servers)

    @classmethod
    async def from_snapshot(
        cls,
        db: AsyncSession,
        tenant: TenantContext,
        snapshot: dict[str, Any],
        mcp_client: RemoteMCPClient | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> "ToolGateway":
        """Load mounted skills, knowledge bases, and MCP servers from a Release/Draft snapshot."""
        skill_ids = [UUID(str(x)) for x in (snapshot.get("skill_ids") or [])]
        kb_ids = [UUID(str(x)) for x in (snapshot.get("knowledge_base_ids") or [])]
        mcp_ids = [UUID(str(x)) for x in (snapshot.get("mcp_server_ids") or [])]

        skills = await get_skills_by_ids(db, tenant, skill_ids)
        mcp_servers = await get_mcp_servers_by_ids(db, tenant, mcp_ids)
        return cls(
            db=db,
            tenant=tenant,
            skills=skills,
            kb_ids=kb_ids,
            mcp_servers=mcp_servers,
            mcp_client=mcp_client,
            circuit_breaker=circuit_breaker,
        )

    def _build_tool_schemas(self, mcp_servers: list[MCPServer]) -> None:
        if self._skills_by_slug:
            self._openai_tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": "load_skill",
                        "description": (
                            "Load full markdown instructions for an available skill by its slug."
                        ),
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "slug": {
                                    "type": "string",
                                    "enum": sorted(self._skills_by_slug),
                                    "description": "The slug of the skill to load.",
                                }
                            },
                            "required": ["slug"],
                        },
                    },
                }
            )

        if self._kb_ids:
            self._openai_tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": "search_knowledge",
                        "description": (
                            "Search mounted knowledge bases using hybrid semantic + keyword search."
                        ),
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "query": {
                                    "type": "string",
                                    "description": "Search query text.",
                                },
                                "top_k": {
                                    "type": "integer",
                                    "default": 5,
                                    "minimum": 1,
                                    "maximum": 10,
                                },
                            },
                            "required": ["query"],
                        },
                    },
                }
            )

        for server in mcp_servers:
            for tool in server.cached_tools or []:
                remote_name = str(tool.get("name") or "").strip()
                if not remote_name:
                    continue
                exposed_name = remote_name
                if exposed_name in self._mcp_tool_map or exposed_name in {
                    "load_skill",
                    "search_knowledge",
                }:
                    exposed_name = f"{server.name.lower().replace(' ', '_')}__{remote_name}"
                self._mcp_tool_map[exposed_name] = (server, remote_name)
                self._openai_tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": exposed_name,
                            "description": str(tool.get("description") or ""),
                            "parameters": tool.get("inputSchema")
                            or {"type": "object", "properties": {}},
                        },
                    }
                )

    @property
    def openai_tools(self) -> list[dict[str, Any]]:
        """Return OpenAI-compatible tool definitions for the LLM request."""
        return self._openai_tools

    def build_skill_catalog_prompt(self) -> str:
        """Build compact Progressive Disclosure catalog injected into the system prompt."""
        if not self._skills_by_slug:
            return ""
        lines = [
            "Available Skills (call `load_skill` with the slug when you need full instructions):"
        ]
        for slug in sorted(self._skills_by_slug):
            skill = self._skills_by_slug[slug]
            lines.append(f"- `{slug}`: {skill.description}")
        return "\n".join(lines)

    def resolve_source(self, tool_name: str) -> str:
        if tool_name == "load_skill":
            return "skill"
        if tool_name == "search_knowledge":
            return "rag"
        if tool_name in self._mcp_tool_map:
            return "mcp"
        return "unknown"

    async def execute_batch(self, calls: list[ToolCallRequest]) -> list[ToolExecutionResult]:
        """Execute multiple tool calls concurrently while preserving input order."""
        if not calls:
            return []
        return list(await asyncio.gather(*(self._execute_one(call) for call in calls)))

    async def _execute_one(self, call: ToolCallRequest) -> ToolExecutionResult:
        started = time.perf_counter()
        source = self.resolve_source(call.tool_name)
        try:
            if source == "skill":
                output = self._run_load_skill(call.arguments)
            elif source == "rag":
                output = await asyncio.wait_for(
                    self._run_search_knowledge(call.arguments),
                    timeout=self._default_timeout,
                )
            elif source == "mcp":
                server, remote_name = self._mcp_tool_map[call.tool_name]
                output = await self._run_mcp_tool(server, remote_name, call.arguments)
            else:
                raise ValueError(f"Unknown tool '{call.tool_name}'.")

            return ToolExecutionResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                source=source,
                status="ok",
                output=output,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            return ToolExecutionResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                source=source,
                status="error",
                output=json.dumps({"error": str(exc)}, ensure_ascii=False),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    def _run_load_skill(self, arguments: dict[str, Any]) -> str:
        slug = str(arguments.get("slug") or "").strip()
        skill = self._skills_by_slug.get(slug)
        if skill is None:
            raise ValueError(f"Skill '{slug}' is not mounted on this agent.")
        return f"# Skill: {skill.name} (v{skill.version})\n\n{skill.instructions_md}"

    async def _run_search_knowledge(self, arguments: dict[str, Any]) -> str:
        query = str(arguments.get("query") or "").strip()
        if not query:
            raise ValueError("Missing required parameter 'query'.")
        top_k = max(1, min(10, int(arguments.get("top_k") or 5)))
        chunks = await retrieve_hybrid(
            db=self._db,
            tenant=self._tenant,
            kb_ids=self._kb_ids,
            query=query,
            top_k=top_k,
        )
        payload = [
            {
                "content": c.content,
                "score": c.score,
                "metadata": c.metadata,
            }
            for c in chunks
        ]
        return json.dumps({"results": payload}, ensure_ascii=False)

    async def _run_mcp_tool(
        self,
        server: MCPServer,
        remote_name: str,
        arguments: dict[str, Any],
    ) -> str:
        breaker_key = f"mcp:{server.id}"
        if self._breaker.is_open(breaker_key):
            raise MCPClientError(
                f"Circuit breaker open for MCP server '{server.name}'. Failing fast."
            )

        headers = decrypt_mcp_headers(server)
        timeout_s = max(0.5, server.timeout_ms / 1000.0)
        try:
            output = await asyncio.wait_for(
                self._mcp_client.call_tool(
                    endpoint_url=server.endpoint_url,
                    tool_name=remote_name,
                    arguments=arguments,
                    headers=headers,
                    timeout_seconds=timeout_s,
                ),
                timeout=timeout_s,
            )
            self._breaker.record_success(breaker_key)
            return output
        except Exception:
            self._breaker.record_failure(breaker_key)
            raise
