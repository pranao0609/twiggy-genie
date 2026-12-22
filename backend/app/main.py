"""FastAPI application entrypoint for Twiggy Genie (Stage 2 foundation)."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, cart, catalogue, eval_token, health, orders, profile
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging

logger = logging.getLogger("twiggy_genie.http")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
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
    app.include_router(orders.router)

    return app


app = create_app()
