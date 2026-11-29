"""Native stateless ReAct AgentEngine implementation (V1 default engine)."""

import asyncio
import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.modules.observability.tracer import TraceCollector
from app.modules.runtime.engine import AgentRunRequest, engine_registry
from app.modules.runtime.events import RuntimeEvent
from app.modules.runtime.memory import ContextManager, DefaultContextManager, MemoryStore
from app.modules.runtime.model_gateway import ModelGateway, ModelGatewayError, ModelTarget

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


def render_prompt_template(template: str, variables: dict[str, Any]) -> str:
    """Replace {{var}} placeholders with provided runtime variables."""
    if not variables:
        return template

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return str(variables[key]) if key in variables else match.group(0)

    return _VAR_PATTERN.sub(_replace, template)


class NativeReActEngine:
    """Stateless async ReAct execution engine implementing the AgentEngine Protocol."""

    engine_name = "native_react"

    def __init__(
        self,
        model_gateway: ModelGateway | None = None,
        context_manager: ContextManager | None = None,
    ) -> None:
        self._model_gateway = model_gateway or ModelGateway()
        self._context_manager = context_manager or DefaultContextManager()

    async def execute_stream(
        self,
        request: AgentRunRequest,
        targets: list[ModelTarget],
        memory_store: MemoryStore,
        tracer: TraceCollector,
    ) -> AsyncIterator[RuntimeEvent]:
        """Run one ReAct turn, yielding unified RuntimeEvents and updating memory & traces."""
        release_version = str(request.release_snapshot.get("release_version") or "draft")
        yield RuntimeEvent(
            event="meta",
            data={
                "trace_id": str(request.trace_id),
                "session_id": str(request.session_id),
                "release_version": release_version,
                "engine": self.engine_name,
            },
        )

        raw_prompt = str(
            request.release_snapshot.get("system_prompt") or "You are a helpful AI assistant."
        )
        system_prompt = render_prompt_template(raw_prompt, request.variables)
        temperature = float(request.release_snapshot.get("temperature", 0.7))
        max_tokens = int(request.release_snapshot.get("max_tokens", 2048))

        history = await memory_store.load_short_term(request.tenant, request.session_id)
        recalled = await memory_store.recall_long_term(
            request.tenant, request.agent_id, request.user_input
        )

        new_messages: list[dict[str, Any]] = [{"role": "user", "content": request.user_input}]
        working_history = [*history, *new_messages]

        deadline = time.perf_counter() + request.timeout_seconds
        final_answer_parts: list[str] = []

        try:
            for step in range(1, request.max_steps + 1):
                if time.perf_counter() > deadline:
                    raise TimeoutError(
                        f"Agent execution exceeded timeout ({request.timeout_seconds}s)."
                    )

                yield RuntimeEvent(event="step_start", data={"step": step})

                messages = await self._context_manager.prepare_context(
                    system_prompt=system_prompt,
                    history=working_history,
                    recalled_memory=recalled,
                    policy=request.context_policy,
                )

                step_started_at = datetime.now(UTC)
                step_perf = time.perf_counter()
                step_text_parts: list[str] = []
                step_prompt_tokens = 0
                step_completion_tokens = 0
                model_used = targets[0].model_name if targets else ""

                async for chunk in self._model_gateway.stream_chat(
                    targets=targets,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    if chunk.model_used:
                        model_used = chunk.model_used
                    if chunk.delta_text:
                        tracer.mark_first_token()
                        step_text_parts.append(chunk.delta_text)
                        yield RuntimeEvent(event="token", data={"delta": chunk.delta_text})
                    if chunk.prompt_tokens or chunk.completion_tokens:
                        step_prompt_tokens = chunk.prompt_tokens
                        step_completion_tokens = chunk.completion_tokens

                step_text = "".join(step_text_parts)
                step_latency_ms = int((time.perf_counter() - step_perf) * 1000)
                tracer.add_usage(step_prompt_tokens, step_completion_tokens)
                tracer.add_span(
                    span_type="llm",
                    name=f"llm.chat:{model_used}",
                    started_at=step_started_at,
                    latency_ms=step_latency_ms,
                    attributes={
                        "step": step,
                        "model": model_used,
                        "prompt_tokens": step_prompt_tokens,
                        "completion_tokens": step_completion_tokens,
                    },
                    input_data={"message_count": len(messages)},
                    output_data={"preview": step_text[:300]},
                )

                final_answer_parts.append(step_text)
                assistant_msg = {"role": "assistant", "content": step_text}
                new_messages.append(assistant_msg)
                working_history.append(assistant_msg)
                # Phase 2 will handle tool_calls dispatch via ToolGateway before exiting loop
                break

            final_answer = "".join(final_answer_parts)
            tracer.output_preview = final_answer
            await memory_store.append_short_term(
                request.tenant,
                request.session_id,
                new_messages,
                trace_id=request.trace_id,
            )

            yield RuntimeEvent(
                event="done",
                data={
                    "trace_id": str(request.trace_id),
                    "session_id": str(request.session_id),
                    "usage": {
                        "prompt_tokens": tracer.prompt_tokens,
                        "completion_tokens": tracer.completion_tokens,
                        "total_tokens": tracer.prompt_tokens + tracer.completion_tokens,
                    },
                    "ttft_ms": tracer.ttft_ms,
                    "total_latency_ms": tracer.total_latency_ms(),
                },
            )
        except (TimeoutError, ModelGatewayError, asyncio.CancelledError, Exception) as exc:
            tracer.status = "error"
            tracer.error_message = str(exc)
            yield RuntimeEvent(
                event="error",
                data={
                    "code": type(exc).__name__,
                    "message": str(exc),
                    "trace_id": str(request.trace_id),
                },
            )

    def run_stream(self, request: AgentRunRequest) -> AsyncIterator[RuntimeEvent]:
        """Protocol entrypoint; runtime router calls execute_stream with resolved dependencies."""
        raise NotImplementedError("Use execute_stream with resolved ModelTargets and MemoryStore.")


default_native_engine = NativeReActEngine()
engine_registry.register(default_native_engine)
