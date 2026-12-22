"""Request-scoped ContextVar state for authenticated MCP tool invocations.

Never stores global mutable user state. Every HTTP request sets these variables
on entry and resets them unconditionally in a finally block.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker


@dataclass(frozen=True)
class McpRequestContext:
    user_id: uuid.UUID
    trace_id: str
    session_factory: sessionmaker[Session]


_mcp_context_var: ContextVar[McpRequestContext | None] = ContextVar("twiggy_mcp_context", default=None)


def set_mcp_context(ctx: McpRequestContext) -> Token[McpRequestContext | None]:
    return _mcp_context_var.set(ctx)


def reset_mcp_context(token: Token[McpRequestContext | None]) -> None:
    _mcp_context_var.reset(token)


def get_mcp_context() -> McpRequestContext:
    ctx = _mcp_context_var.get()
    if ctx is None:
        raise RuntimeError("MCP request context is not initialized (missing Bearer authentication).")
    return ctx
