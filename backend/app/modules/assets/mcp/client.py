"""Async Remote MCP JSON-RPC 2.0 client (Streamable HTTP) for tool discovery and invocation."""

from typing import Any
from uuid import uuid4

import httpx


class MCPClientError(RuntimeError):
    """Raised when a remote MCP server returns an HTTP or JSON-RPC error."""


class RemoteMCPClient:
    """Stateless async client speaking MCP JSON-RPC 2.0 over Streamable HTTP."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._external_client = http_client

    async def _rpc(
        self,
        endpoint_url: str,
        method: str,
        params: dict[str, Any],
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 15.0,
    ) -> dict[str, Any]:
        req_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            **(headers or {}),
        }
        payload = {
            "jsonrpc": "2.0",
            "id": str(uuid4()),
            "method": method,
            "params": params,
        }

        if self._external_client is not None:
            resp = await self._external_client.post(
                endpoint_url, headers=req_headers, json=payload, timeout=timeout_seconds
            )
        else:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(endpoint_url, headers=req_headers, json=payload)

        if resp.status_code >= 400:
            raise MCPClientError(f"MCP HTTP {resp.status_code}: {resp.text[:300]}")

        body = resp.json()
        if "error" in body and body["error"] is not None:
            err = body["error"]
            raise MCPClientError(f"MCP RPC error {err.get('code')}: {err.get('message')}")
        return body.get("result") or {}

    async def list_tools(
        self,
        endpoint_url: str,
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 15.0,
    ) -> list[dict[str, Any]]:
        """Discover available tools via MCP `tools/list`."""
        result = await self._rpc(
            endpoint_url=endpoint_url,
            method="tools/list",
            params={},
            headers=headers,
            timeout_seconds=timeout_seconds,
        )
        tools = result.get("tools") or []
        return [t for t in tools if isinstance(t, dict) and t.get("name")]

    async def call_tool(
        self,
        endpoint_url: str,
        tool_name: str,
        arguments: dict[str, Any],
        headers: dict[str, str] | None = None,
        timeout_seconds: float = 15.0,
    ) -> str:
        """Invoke a remote MCP tool via `tools/call` and return text output."""
        result = await self._rpc(
            endpoint_url=endpoint_url,
            method="tools/call",
            params={"name": tool_name, "arguments": arguments},
            headers=headers,
            timeout_seconds=timeout_seconds,
        )
        if result.get("isError"):
            raise MCPClientError(f"MCP tool '{tool_name}' returned error: {result}")

        content_blocks = result.get("content") or []
        if isinstance(content_blocks, list):
            texts = [
                str(block.get("text"))
                for block in content_blocks
                if isinstance(block, dict) and block.get("text") is not None
            ]
            if texts:
                return "\n".join(texts)
        return str(result)
