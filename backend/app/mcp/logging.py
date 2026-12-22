"""Structured execution logging for MCP tool calls.

Never logs Bearer JWTs, passwords, confirmation tokens, high-value approval tokens,
raw SQL, or sensitive personal data.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

logger = logging.getLogger("twiggy_genie.mcp")


def log_tool_execution(
    *,
    trace_id: str,
    tool_name: str,
    user_id: uuid.UUID | None,
    started_at: datetime,
    ended_at: datetime,
    latency_ms: int,
    success: bool,
    error_code: str | None = None,
) -> None:
    logger.info(
        f"mcp.tool.{tool_name}",
        extra={
            "trace_id": trace_id,
            "component": "mcp",
            "action": tool_name,
            "user_id": str(user_id) if user_id is not None else None,
            "started_at": started_at.isoformat(),
            "ended_at": ended_at.isoformat(),
            "latency_ms": latency_ms,
            "outcome": "ok" if success else "error",
            "error_code": error_code,
        },
    )
