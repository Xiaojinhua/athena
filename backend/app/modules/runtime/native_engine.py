"""Native stateless ReAct AgentEngine implementation (V1/V2 default engine)."""

import asyncio
import json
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
from app.modules.runtime.tool_gateway import ToolCallRequest, ToolGateway

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


def render_prompt_template(template: str, variables: dict[str, Any]) -> str:
    """Replace {{var}} placeholders with provided runtime variables."""
    if not variables:
        return template

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return str(variables[key]) if key in variables else match.group(0)

    return _VAR_PATTERN.sub(_replace, template)


def _merge_tool_call_deltas(
    accumulated: dict[int, dict[str, Any]], deltas: list[dict[str, Any]]
) -> None:
    """Merge OpenAI streaming tool_calls deltas by index into complete tool call dicts."""
    for delta in deltas:
        idx = int(delta.get("index", 0))
        entry = accumulated.setdefault(
            idx,
            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
        )
        if delta.get("id"):
            entry["id"] = str(delta["id"])
        fn = delta.get("function") or {}
        if fn.get("name"):
            entry["function"]["name"] += str(fn["name"])
        if fn.get("arguments"):
            entry["function"]["arguments"] += str(fn["arguments"])


def _parse_tool_arguments(raw_args: str) -> dict[str, Any]:
    if not raw_args or not raw_args.strip():
        return {}
    try:
        parsed = json.loads(raw_args)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        return {"raw": raw_args}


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
        tool_gateway: ToolGateway | None = None,
    ) -> AsyncIterator[RuntimeEvent]:
        """Run a multi-step ReAct turn, yielding unified RuntimeEvents and updating traces."""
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
        merged_variables: dict[str, Any] = {}
        raw_schema = request.release_snapshot.get("variables_schema")
        if isinstance(raw_schema, dict):
            for var_name, spec in raw_schema.items():
                if isinstance(spec, dict) and spec.get("default_value") not in (None, ""):
                    merged_variables[var_name] = spec["default_value"]
        for var_name, val in request.variables.items():
            if val not in (None, ""):
                merged_variables[var_name] = val
        system_prompt = render_prompt_template(raw_prompt, merged_variables)
        if tool_gateway is not None:
            skill_catalog = tool_gateway.build_skill_catalog_prompt()
            if skill_catalog:
                system_prompt = f"{system_prompt}\n\n{skill_catalog}"

        temperature = float(request.release_snapshot.get("temperature", 0.7))
        max_tokens = int(request.release_snapshot.get("max_tokens", 2048))
        openai_tools = tool_gateway.openai_tools if tool_gateway is not None else None

        history = await memory_store.load_short_term(request.tenant, request.session_id)
        recalled = await memory_store.recall_long_term(
            request.tenant, request.agent_id, request.user_input
        )

        new_messages: list[dict[str, Any]] = [{"role": "user", "content": request.user_input}]
        working_history = [*history, *new_messages]

        deadline = time.perf_counter() + request.timeout_seconds
        final_answer = ""
        completed = False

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
                accumulated_tool_calls: dict[int, dict[str, Any]] = {}
                step_prompt_tokens = 0
                step_completion_tokens = 0
                model_used = targets[0].model_name if targets else ""

                async for chunk in self._model_gateway.stream_chat(
                    targets=targets,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    tools=openai_tools or None,
                ):
                    if chunk.model_used:
                        model_used = chunk.model_used
                    if chunk.delta_text:
                        tracer.mark_first_token()
                        step_text_parts.append(chunk.delta_text)
                        yield RuntimeEvent(event="token", data={"delta": chunk.delta_text})
                    if chunk.tool_calls_delta:
                        _merge_tool_call_deltas(accumulated_tool_calls, chunk.tool_calls_delta)
                    if chunk.prompt_tokens or chunk.completion_tokens:
                        step_prompt_tokens = chunk.prompt_tokens
                        step_completion_tokens = chunk.completion_tokens

                step_text = "".join(step_text_parts)
                step_latency_ms = int((time.perf_counter() - step_perf) * 1000)
                ordered_tool_calls = [
                    accumulated_tool_calls[i] for i in sorted(accumulated_tool_calls)
                ]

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
                        "tool_call_count": len(ordered_tool_calls),
                    },
                    input_data={"message_count": len(messages)},
                    output_data={"preview": step_text[:300]},
                )

                if ordered_tool_calls and tool_gateway is not None:
                    assistant_msg: dict[str, Any] = {
                        "role": "assistant",
                        "content": step_text,
                        "tool_calls": ordered_tool_calls,
                    }
                    new_messages.append(assistant_msg)
                    working_history.append(assistant_msg)

                    call_requests: list[ToolCallRequest] = []
                    for tc in ordered_tool_calls:
                        fn_name = str(tc["function"]["name"])
                        args = _parse_tool_arguments(str(tc["function"]["arguments"]))
                        call_id = str(tc.get("id") or f"call_{step}_{len(call_requests)}")
                        tc["id"] = call_id
                        call_requests.append(
                            ToolCallRequest(call_id=call_id, tool_name=fn_name, arguments=args)
                        )
                        yield RuntimeEvent(
                            event="tool_call_start",
                            data={
                                "call_id": call_id,
                                "source": tool_gateway.resolve_source(fn_name),
                                "tool_name": fn_name,
                                "arguments": args,
                            },
                        )

                    tool_started_at = datetime.now(UTC)
                    results = await tool_gateway.execute_batch(call_requests)

                    for res in results:
                        truncated = self._context_manager.truncate_tool_output(
                            res.output, request.context_policy
                        )
                        span_type = res.source if res.source in {"skill", "rag"} else "tool"
                        tracer.add_span(
                            span_type=span_type,
                            name=f"{res.source}.{res.tool_name}",
                            started_at=tool_started_at,
                            latency_ms=res.latency_ms,
                            status=res.status,
                            attributes={"call_id": res.call_id, "source": res.source},
                            output_data={"preview": truncated[:300]},
                        )
                        yield RuntimeEvent(
                            event="tool_call_result",
                            data={
                                "call_id": res.call_id,
                                "tool_name": res.tool_name,
                                "source": res.source,
                                "status": res.status,
                                "latency_ms": res.latency_ms,
                                "result_preview": truncated[:300],
                            },
                        )
                        tool_msg = {
                            "role": "tool",
                            "tool_call_id": res.call_id,
                            "content": truncated,
                        }
                        new_messages.append(tool_msg)
                        working_history.append(tool_msg)

                    continue

                final_answer = step_text
                assistant_msg = {"role": "assistant", "content": step_text}
                new_messages.append(assistant_msg)
                working_history.append(assistant_msg)
                completed = True
                break

            if not completed:
                raise RuntimeError(
                    f"Agent reached max_steps={request.max_steps} without finishing."
                )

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
