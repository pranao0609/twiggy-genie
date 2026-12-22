"""Argon2id password hashing and signed JWT access token helpers."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings


# Argon2id is the default algorithm in argon2-cffi (RFC 9106 recommended).
_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def hash_unusable_password() -> str:
    """Generate an unusable Argon2id hash for eval-only accounts."""
    return _password_hasher.hash(secrets.token_urlsafe(48))


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Constant-time Argon2id password verification."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    user_id: uuid.UUID,
    *,
    is_eval_user: bool = False,
    expires_minutes: int | None = None,
) -> str:
    """Mint a signed JWT access token bound to user_id."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl = expires_minutes if expires_minutes is not None else settings.jwt_access_token_expire_minutes
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
        "eval": is_eval_user,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify signature & expiry and return decoded JWT claims.

    Raises jwt.PyJWTError on invalid, tampered, or expired tokens.
    """
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "exp", "iat"]},
    )
