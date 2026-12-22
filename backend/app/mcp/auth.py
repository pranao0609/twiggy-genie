"""Bearer-token ASGI authentication middleware for the remote /mcp endpoint.

Reuses app.auth.dependencies.authenticate_bearer_token(token, db) verbatim.
Never introduces a second JWT implementation and never trusts caller-supplied user_id.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.dependencies import authenticate_bearer_token
from app.core.errors import AppError
from app.mcp.context import McpRequestContext, reset_mcp_context, set_mcp_context


class BearerAuthMcpMiddleware:
    """ASGI wrapper enforcing Authorization: Bearer <JWT> on every /mcp request."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        session_factory_provider: Callable[[], sessionmaker[Session]],
    ) -> None:
        self.app = app
        self._session_factory_provider = session_factory_provider

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        trace_id = headers.get("x-trace-id") or f"mcp_{uuid.uuid4().hex[:16]}"
        auth_header = headers.get("authorization")
        if auth_header is None:
            resp = JSONResponse(
                status_code=401,
                content={"error": {"code": "UNAUTHORIZED", "message": "Missing Authorization Bearer token."}},
                headers={"WWW-Authenticate": "Bearer", "X-Trace-Id": trace_id},
            )
            await resp(scope, receive, send)
            return

        parts = auth_header.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            resp = JSONResponse(
                status_code=401,
                content={"error": {"code": "UNAUTHORIZED", "message": "Invalid Authorization Bearer token."}},
                headers={"WWW-Authenticate": "Bearer", "X-Trace-Id": trace_id},
            )
            await resp(scope, receive, send)
            return

        raw_token = parts[1].strip()
        try:
            session_factory = self._session_factory_provider()
            with session_factory() as db:
                user, _ = authenticate_bearer_token(raw_token, db)
                user_id = user.id
        except AppError as exc:
            resp = JSONResponse(
                status_code=exc.status_code,
                content={"error": {"code": exc.code, "message": exc.message}},
                headers={"WWW-Authenticate": "Bearer", "X-Trace-Id": trace_id},
            )
            await resp(scope, receive, send)
            return
        except Exception:
            resp = JSONResponse(
                status_code=500,
                content={"error": {"code": "INTERNAL_ERROR", "message": "Internal MCP authentication error."}},
                headers={"X-Trace-Id": trace_id},
            )
            await resp(scope, receive, send)
            return

        ctx = McpRequestContext(user_id=user_id, trace_id=trace_id, session_factory=session_factory)
        token = set_mcp_context(ctx)
        response_started = False

        async def _send_wrapper(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, _send_wrapper)
        except Exception:
            # Never leak stack traces, SQL, or tokens; never send a second response if already started.
            if not response_started:
                resp = JSONResponse(
                    status_code=500,
                    content=json.loads(
                        json.dumps(
                            {"error": {"code": "INTERNAL_ERROR", "message": "Internal MCP server error."}}
                        )
                    ),
                    headers={"X-Trace-Id": trace_id},
                )
                await resp(scope, receive, send)
        finally:
            reset_mcp_context(token)
