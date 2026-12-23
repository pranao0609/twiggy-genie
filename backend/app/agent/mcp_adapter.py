"""MCP Streamable HTTP client adapter for the LangGraph Genie Agent (Stage 12).

Always invokes the real eight-tool MCP server at /mcp/ using the official Python
MCP SDK (ClientSession + streamable_http_client). Never calls commerce services directly
and never persists the caller's Bearer token in checkpoints or logs.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import anyio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.events import safe_error_summary, summarize_tool_args, summarize_tool_result

TRANSIENT_ERROR_CODES = frozenset({"INTERNAL_ERROR", "MCP_TIMEOUT", "MCP_UNAVAILABLE"})

# Explicit tool mutability classification for safe retry behavior
READ_ONLY_MCP_TOOLS = frozenset({"search_restaurants", "get_menu", "view_cart", "track_order"})
MUTATING_NON_IDEMPOTENT_TOOLS = frozenset({"add_to_cart", "preview_order", "cancel_order"})
IDEMPOTENT_MUTATING_TOOLS = frozenset({"place_order"})


def _can_retry_tool(tool_name: str, arguments: dict[str, Any]) -> bool:
    """Only retry read-only tools or mutating tools with a verified idempotency_key."""
    if tool_name in READ_ONLY_MCP_TOOLS:
        return True
    if tool_name in IDEMPOTENT_MUTATING_TOOLS:
        key = arguments.get("idempotency_key")
        return isinstance(key, str) and bool(key.strip())
    return False


class McpToolCallError(Exception):
    def __init__(self, error_code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.retryable = retryable


def _parse_mcp_result(result: Any) -> dict[str, Any]:
    if not getattr(result, "content", None):
        return {}
    text = result.content[0].text
    if result.isError and "{" in text and not text.lstrip().startswith("{"):
        text = text[text.index("{"):]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        if result.isError:
            raise McpToolCallError("MCP_TOOL_ERROR", "MCP tool returned an error.", retryable=False) from None
        return {"raw_text": text}
    if result.isError:
        code = str(parsed.get("error_code", "MCP_TOOL_ERROR"))
        msg = str(parsed.get("message", "Tool execution failed."))
        retryable = bool(parsed.get("retryable", False)) or code in TRANSIENT_ERROR_CODES
        raise McpToolCallError(code, msg, retryable=retryable)
    return parsed


class GenieMcpAdapter:
    """Thin transport adapter binding a single request's Bearer token to /mcp/ calls."""

    def __init__(
        self,
        *,
        bearer_token: str,
        endpoint_url: str = "http://127.0.0.1:8000/mcp/",
        asgi_app: Any | None = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 1,
        event_callback: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self._bearer_token = bearer_token
        self._endpoint_url = endpoint_url if endpoint_url.endswith("/") else f"{endpoint_url}/"
        self._asgi_app = asgi_app
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._event_callback = event_callback

    def _emit(self, event_type: str, data: dict[str, Any]) -> None:
        if self._event_callback is not None:
            try:
                self._event_callback(event_type, data)
            except Exception:
                # Never allow observability callbacks to break commerce execution
                pass

    async def acall_tool(self, tool_name: str, arguments: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """Call one of the 8 MCP tools over Streamable HTTP with retry-safety rules."""
        last_exc: Exception | None = None
        retry_allowed = _can_retry_tool(tool_name, arguments)
        attempts = max(1, (self._max_retries + 1) if retry_allowed else 1)
        input_summary = summarize_tool_args(tool_name, arguments)

        for attempt in range(attempts):
            t0 = time.perf_counter()
            self._emit(
                "tool.started",
                {
                    "tool": tool_name,
                    "status": "started",
                    "attempt": attempt + 1,
                    "input_summary": input_summary,
                },
            )
            try:
                transport = httpx.ASGITransport(app=self._asgi_app) if self._asgi_app is not None else None
                base_url = "http://testserver" if self._asgi_app is not None else None
                url = "http://testserver/mcp/" if self._asgi_app is not None else self._endpoint_url

                async with httpx.AsyncClient(
                    transport=transport,
                    base_url=base_url,
                    headers={"Authorization": f"Bearer {self._bearer_token}"},
                    timeout=self._timeout_seconds,
                    follow_redirects=True,
                ) as http_client:
                    async with streamable_http_client(url=url, http_client=http_client) as (read_s, write_s, _):
                        async with ClientSession(read_s, write_s) as session:
                            await session.initialize()
                            res = await session.call_tool(tool_name, arguments)
                # Parse outside anyio TaskGroup so McpToolCallError is never wrapped in ExceptionGroup.
                data = _parse_mcp_result(res)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                self._emit(
                    "tool.completed",
                    {
                        "tool": tool_name,
                        "status": "completed",
                        "latency_ms": latency_ms,
                        "summary": summarize_tool_result(tool_name, data),
                    },
                )
                return data, latency_ms
            except McpToolCallError as exc:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                # Never retry policy, validation, confirmation, or auth errors
                if not exc.retryable or attempt >= attempts - 1:
                    self._emit(
                        "tool.failed",
                        {
                            "tool": tool_name,
                            "status": "failed",
                            "latency_ms": latency_ms,
                            "error_code": exc.error_code,
                            "summary": safe_error_summary(exc.error_code),
                            "retryable": exc.retryable,
                        },
                    )
                    raise
                self._emit(
                    "tool.retry",
                    {
                        "tool": tool_name,
                        "status": "retrying",
                        "attempt": attempt + 2,
                        "max_attempts": attempts,
                        "reason": safe_error_summary(exc.error_code),
                    },
                )
                last_exc = exc
            except (httpx.TimeoutException, TimeoutError) as exc:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                last_exc = McpToolCallError("MCP_TIMEOUT", "The food ordering service timed out.", retryable=True)
                if attempt >= attempts - 1:
                    self._emit(
                        "tool.failed",
                        {
                            "tool": tool_name,
                            "status": "failed",
                            "latency_ms": latency_ms,
                            "error_code": "MCP_TIMEOUT",
                            "summary": safe_error_summary("MCP_TIMEOUT"),
                            "retryable": True,
                        },
                    )
                    raise last_exc from exc
                self._emit(
                    "tool.retry",
                    {
                        "tool": tool_name,
                        "status": "retrying",
                        "attempt": attempt + 2,
                        "max_attempts": attempts,
                        "reason": safe_error_summary("MCP_TIMEOUT"),
                    },
                )
            except httpx.HTTPError as exc:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                last_exc = McpToolCallError("MCP_UNAVAILABLE", "Unable to reach the food ordering service.", retryable=True)
                if attempt >= attempts - 1:
                    self._emit(
                        "tool.failed",
                        {
                            "tool": tool_name,
                            "status": "failed",
                            "latency_ms": latency_ms,
                            "error_code": "MCP_UNAVAILABLE",
                            "summary": safe_error_summary("MCP_UNAVAILABLE"),
                            "retryable": True,
                        },
                    )
                    raise last_exc from exc
                self._emit(
                    "tool.retry",
                    {
                        "tool": tool_name,
                        "status": "retrying",
                        "attempt": attempt + 2,
                        "max_attempts": attempts,
                        "reason": safe_error_summary("MCP_UNAVAILABLE"),
                    },
                )

        raise last_exc or McpToolCallError("MCP_UNAVAILABLE", "MCP call failed.", retryable=False)

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """Synchronous helper running acall_tool via anyio."""
        return anyio.run(self.acall_tool, tool_name, arguments)
