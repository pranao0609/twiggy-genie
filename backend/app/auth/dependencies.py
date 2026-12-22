"""FastAPI authentication dependencies deriving identity strictly from Bearer JWT."""

from __future__ import annotations

import uuid
from typing import Any

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import decode_access_token
from app.core.errors import AppError
from app.db.models import RevokedToken, User
from app.db.session import get_db

_bearer_scheme = HTTPBearer(auto_error=False)


def authenticate_bearer_token(token: str, db: Session) -> tuple[User, dict[str, Any]]:
    """Verify a raw Bearer JWT, check revocation store, and return (User, claims).

    Designed for reuse by both FastAPI REST dependencies and future /mcp Streamable
    HTTP middleware without trusting caller-supplied user IDs.
    """
    try:
        claims = decode_access_token(token)
        user_id = uuid.UUID(str(claims["sub"]))
        jti = str(claims["jti"]).strip()
        if not jti or len(jti) > 32:
            raise ValueError("Invalid token jti claim.")
    except jwt.ExpiredSignatureError as exc:
        raise AppError("UNAUTHORIZED", "Access token has expired.", status_code=401) from exc
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AppError("UNAUTHORIZED", "Invalid access token.", status_code=401) from exc

    revoked = db.scalar(select(RevokedToken.jti).where(RevokedToken.jti == jti))
    if revoked is not None:
        raise AppError("UNAUTHORIZED", "Access token has been revoked.", status_code=401)

    user = db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise AppError("UNAUTHORIZED", "Authenticated user account not found or inactive.", status_code=401)
    return user, claims


def get_current_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[User, dict[str, Any]]:
    """Authenticate request using Authorization: Bearer <jwt> and return (User, claims)."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError("UNAUTHORIZED", "Missing or invalid Authorization Bearer token.", status_code=401)
    return authenticate_bearer_token(credentials.credentials, db)


def get_current_user(
    auth: tuple[User, dict[str, Any]] = Depends(get_current_auth),
) -> User:
    """Authenticate request and return only the User ORM instance."""
    return auth[0]


def get_optional_auth(
    request: Request,
    db: Session = Depends(get_db),
) -> tuple[User, dict[str, Any]] | None:
    """Optional Bearer auth for catalogue routes.

    Returns None ONLY when no Authorization header is provided.
    If ANY Authorization header IS present (including non-Bearer schemes),
    invalid/expired/revoked tokens return 401.
    """
    auth_header = request.headers.get("Authorization")
    if auth_header is None:
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AppError("UNAUTHORIZED", "Invalid Authorization Bearer token.", status_code=401)
    return authenticate_bearer_token(parts[1].strip(), db)
