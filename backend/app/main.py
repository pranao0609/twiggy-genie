"""FastAPI application entrypoint for Twiggy Genie (Stage 2 foundation)."""

from __future__ import annotations

import inspect
import logging
import time
import uuid
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from app.api import agent, auth, cart, catalogue, eval_token, health, orders, preferences, profile
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import get_db, get_session_factory
from app.mcp.auth import BearerAuthMcpMiddleware
from app.mcp.server import create_mcp_server

logger = logging.getLogger("twiggy_genie.http")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    mcp = create_mcp_server()
    mcp_http_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(mcp.session_manager.run())
            yield

    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        trace_id = request.headers.get("X-Trace-Id") or f"req_{uuid.uuid4().hex[:16]}"
        request.state.trace_id = trace_id
        start = time.perf_counter()
        response = await call_next(request)
        latency_ms = int((time.perf_counter() - start) * 1000)
        response.headers["X-Trace-Id"] = trace_id
        logger.info(
            f"{request.method} {request.url.path}",
            extra={
                "trace_id": trace_id,
                "component": "rest",
                "action": f"{request.method} {request.url.path}",
                "status_code": response.status_code,
                "latency_ms": latency_ms,
            },
        )
        return response

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(eval_token.router)
    app.include_router(profile.router)
    app.include_router(catalogue.router)
    app.include_router(cart.router)
    app.include_router(preferences.router)
    app.include_router(orders.router)
    app.include_router(agent.router)

    def _mcp_session_factory_provider():
        override = app.dependency_overrides.get(get_db)
        if override is not None:
            result = override()
            if inspect.isgenerator(result):
                sample_db = next(result)
                try:
                    bind = sample_db.get_bind()
                finally:
                    try:
                        next(result)
                    except StopIteration:
                        pass
            elif hasattr(result, "get_bind"):
                bind = result.get_bind()
            else:
                raise RuntimeError("Unsupported get_db dependency override for MCP session factory.")
            return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)
        return get_session_factory()

    auth_wrapped_mcp = BearerAuthMcpMiddleware(
        mcp_http_app,
        session_factory_provider=_mcp_session_factory_provider,
    )
    app.mount("/mcp", auth_wrapped_mcp)

    return app


app = create_app()
