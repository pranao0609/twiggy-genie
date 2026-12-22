"""Multi-worker safe PostgreSQL fixed-window rate limiter."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import RateLimitBucket, User


def _client_identifier(request: Request) -> str:
    """Extract client IP safely (respecting first hop of X-Forwarded-For when present)."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        raw_ip = forwarded.split(",", 1)[0].strip()
    else:
        raw_ip = request.client.host if request.client else "unknown"
    # Hash IP so raw client IPs are not stored unnecessarily in operational tables.
    return hashlib.sha256(raw_ip.encode("utf-8")).hexdigest()[:24]


def enforce_rate_limit(
    db: Session,
    request: Request,
    *,
    scope: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    """Atomically increment fixed-window counter in PostgreSQL.

    Safe across multiple FastAPI workers/replicas without Redis.
    Raises AppError(429 RATE_LIMITED) with Retry-After when exceeded.
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return

    now = datetime.now(timezone.utc)
    epoch = int(now.timestamp())
    window_epoch = epoch - (epoch % window_seconds)
    window_start = datetime.fromtimestamp(window_epoch, tz=timezone.utc)
    expires_at = window_start + timedelta(seconds=window_seconds * 2)
    retry_after = max(1, (window_epoch + window_seconds) - epoch)
    bucket_key = f"{scope}:{_client_identifier(request)}"

    count = db.execute(
        text(
            """
            INSERT INTO rate_limit_buckets (bucket_key, window_start, count, expires_at)
            VALUES (:bucket_key, :window_start, 1, :expires_at)
            ON CONFLICT (bucket_key, window_start)
            DO UPDATE SET count = rate_limit_buckets.count + 1
            RETURNING count
            """
        ),
        {
            "bucket_key": bucket_key,
            "window_start": window_start,
            "expires_at": expires_at,
        },
    ).scalar_one()

    # Opportunistic bounded cleanup of expired rows so the table stays small.
    db.execute(delete(RateLimitBucket).where(RateLimitBucket.expires_at < now))
    db.commit()

    if int(count) > limit:
        raise AppError(
            "RATE_LIMITED",
            f"Too many requests for {scope}. Please retry later.",
            status_code=429,
            details={"scope": scope, "retry_after_seconds": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


def enforce_eval_user_cap(db: Session) -> None:
    """Prevent unbounded database growth from POST /api/eval/token abuse."""
    settings = get_settings()
    eval_count = int(
        db.scalar(select(func.count()).select_from(User).where(User.is_eval_user.is_(True))) or 0
    )
    if eval_count >= settings.max_eval_users:
        raise AppError(
            "RATE_LIMITED",
            "Maximum active evaluation user capacity reached. Please retry later.",
            status_code=429,
            details={"max_eval_users": settings.max_eval_users},
            headers={"Retry-After": "60"},
        )
