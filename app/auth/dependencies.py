"""FastAPI authentication dependencies deriving identity strictly from Bearer JWT."""

from __future__ import annotations

import uuid

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import decode_access_token
from app.core.errors import AppError
from app.db.models import User
from app.db.session import get_db


_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate request using Authorization: Bearer <jwt>.

    Never accepts caller-supplied user_id as authentication authority.
    """
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError("UNAUTHORIZED", "Missing or invalid Authorization Bearer token.", status_code=401)

    try:
        claims = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(claims["sub"]))
    except jwt.ExpiredSignatureError as exc:
        raise AppError("UNAUTHORIZED", "Access token has expired.", status_code=401) from exc
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AppError("UNAUTHORIZED", "Invalid access token.", status_code=401) from exc

    user = db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise AppError("UNAUTHORIZED", "Authenticated user account not found or inactive.", status_code=401)
    return user
