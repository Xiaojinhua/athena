"""Unified async LLM Model Gateway with OpenAI-compatible streaming, retry, and fallback."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass(slots=True)
class ModelTarget:
    """Resolved upstream model endpoint and credentials."""

    base_url: str
    api_key: str
    model_name: str
    provider_type: str = "openai_compatible"


@dataclass(slots=True)
class LLMStreamChunk:
    """Normalized streaming delta emitted by ModelGateway."""

    delta_text: str = ""
    tool_calls_delta: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model_used: str = ""


class ModelGatewayError(RuntimeError):
    """Raised when all primary and fallback model targets fail."""


class ModelGateway:
    """Stateless async gateway talking to OpenAI-compatible Chat Completions APIs."""

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        max_retries_per_target: int = 1,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._external_client = http_client
        self._max_retries = max_retries_per_target
        self._timeout = timeout_seconds

    async def stream_chat(
        self,
        targets: list[ModelTarget],
        messages: list[dict[str, Any]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream chat completion deltas with retry and automatic fallback across targets."""
        if not targets:
            raise ModelGatewayError("No model target configured for this agent.")

        errors: list[str] = []
        for target in targets:
            for attempt in range(self._max_retries + 1):
                try:
                    async for chunk in self._stream_single_target(
                        target=target,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        tools=tools,
                    ):
                        yield chunk
                    return
                except (httpx.HTTPError, ModelGatewayError) as exc:
                    errors.append(f"{target.model_name} (attempt {attempt + 1}): {exc}")
                    if attempt < self._max_retries:
                        await asyncio.sleep(0.2 * (attempt + 1))

        raise ModelGatewayError("All model targets failed: " + " | ".join(errors))

    async def _stream_single_target(
        self,
        target: ModelTarget,
        messages: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
        tools: list[dict[str, Any]] | None,
    ) -> AsyncIterator[LLMStreamChunk]:
        url = f"{target.base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {target.api_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "model": target.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            body["tools"] = tools

        if self._external_client is not None:
            async for chunk in self._execute_stream(
                self._external_client, url, headers, body, target
            ):
                yield chunk
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async for chunk in self._execute_stream(client, url, headers, body, target):
                    yield chunk

    async def _execute_stream(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any],
        target: ModelTarget,
    ) -> AsyncIterator[LLMStreamChunk]:
        async with client.stream("POST", url, headers=headers, json=body) as response:
            if response.status_code >= 400:
                err_body = (await response.aread()).decode("utf-8", errors="replace")
                raise ModelGatewayError(f"HTTP {response.status_code}: {err_body[:300]}")

            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    payload = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                usage = payload.get("usage") or {}
                choices = payload.get("choices") or []
                delta_text = ""
                tool_calls_delta: list[dict[str, Any]] = []
                finish_reason: str | None = None

                if choices:
                    choice = choices[0]
                    delta = choice.get("delta") or {}
                    delta_text = delta.get("content") or ""
                    tool_calls_delta = delta.get("tool_calls") or []
                    finish_reason = choice.get("finish_reason")

                if delta_text or tool_calls_delta or finish_reason or usage:
                    yield LLMStreamChunk(
                        delta_text=delta_text,
                        tool_calls_delta=tool_calls_delta,
                        finish_reason=finish_reason,
                        prompt_tokens=int(usage.get("prompt_tokens") or 0),
                        completion_tokens=int(usage.get("completion_tokens") or 0),
                        model_used=target.model_name,
                    )
