"""Interactive authentication endpoints: signup and login."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_auth
from app.core.config import get_settings
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import (
    AuthProfileSummary,
    AuthTokenResponse,
    AuthUserSummary,
    LoginRequest,
    SignupRequest,
)
from app.services.auth_service import login_user, revoke_token, signup_user
from app.services.rate_limit import enforce_rate_limit


class LogoutResponse(BaseModel):
    status: str

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_auth_response(token: str, user, profile) -> AuthTokenResponse:
    return AuthTokenResponse(
        token=token,
        user=AuthUserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_eval_user=user.is_eval_user,
            profile=AuthProfileSummary(
                diet=profile.diet,
                allergens=list(profile.allergens),
                city=profile.city,
                budget_inr=profile.budget_inr,
                default_address_id=profile.default_address_id,
            ),
        ),
    )


@router.post("/signup", response_model=AuthTokenResponse, status_code=201)
def signup(payload: SignupRequest, request: Request, db: Session = Depends(get_db)) -> AuthTokenResponse:
    settings = get_settings()
    enforce_rate_limit(db, request, scope="auth.signup", limit=settings.rate_limit_signup_per_min)
    trace_id = getattr(request.state, "trace_id", None)
    token, user, profile = signup_user(db, payload, trace_id=trace_id)
    return _to_auth_response(token, user, profile)


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> AuthTokenResponse:
    settings = get_settings()
    enforce_rate_limit(db, request, scope="auth.login", limit=settings.rate_limit_login_per_min)
    trace_id = getattr(request.state, "trace_id", None)
    token, user, profile = login_user(db, payload, trace_id=trace_id)
    return _to_auth_response(token, user, profile)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the caller's current Bearer JWT server-side using its jti."""
    user, claims = auth
    trace_id = getattr(request.state, "trace_id", None)
    revoke_token(db, user, claims, trace_id=trace_id)
    return LogoutResponse(status="logged_out")
