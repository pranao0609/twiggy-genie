"""Authentication and evaluation-token user provisioning services."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.security import (
    create_access_token,
    hash_password,
    hash_unusable_password,
    verify_password,
)
from app.core.errors import AppError
from app.db.models import Address, AuditLog, RevokedToken, User, UserProfile
from app.schemas.auth import EvalTokenRequest, LoginRequest, SignupRequest
from app.services.rate_limit import enforce_eval_user_cap


def _is_unique_violation(exc: IntegrityError) -> bool:
    """Detect PostgreSQL SQLSTATE 23505 (unique_violation) without leaking DB details."""
    orig = exc.orig
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return sqlstate == "23505"


def signup_user(db: Session, payload: SignupRequest, *, trace_id: str | None = None) -> tuple[str, User, UserProfile]:
    """Create a new interactive user account, profile, and optional default address.

    Enforces active delivery city consistency when a default address is supplied
    and safely handles concurrent duplicate signups via IntegrityError rollback.
    """
    if payload.address is not None and payload.address.city != payload.city:
        raise AppError(
            "CITY_MISMATCH",
            "Signup default address city must match the active profile city.",
            status_code=422,
            details={"profile_city": payload.city, "address_city": payload.address.city},
        )

    email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise AppError("EMAIL_EXISTS", "An account with this email already exists.", status_code=409)

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        is_eval_user=False,
    )
    db.add(user)
    try:
        db.flush()

        profile = UserProfile(
            user_id=user.id,
            diet=payload.diet,
            allergens=list(payload.allergens),
            city=payload.city,
            budget_inr=payload.budget_inr,
            default_address_id=None,
        )
        db.add(profile)
        db.flush()

        if payload.address is not None:
            addr = Address(
                user_id=user.id,
                label=payload.address.label,
                street_line=payload.address.street_line,
                city=payload.address.city,
                lat=payload.address.lat,
                lng=payload.address.lng,
            )
            db.add(addr)
            db.flush()
            profile.default_address_id = addr.id

        db.add(
            AuditLog(
                user_id=user.id,
                action="auth.signup",
                resource_type="user",
                resource_id=str(user.id),
                outcome="allow",
                metadata_={"city": profile.city, "diet": profile.diet.value},
                trace_id=trace_id,
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_unique_violation(exc):
            raise AppError("EMAIL_EXISTS", "An account with this email already exists.", status_code=409) from None
        raise AppError("CONFLICT", "Unable to create account due to a data conflict.", status_code=409) from None

    db.refresh(user)
    db.refresh(profile)

    token = create_access_token(user.id, is_eval_user=False)
    return token, user, profile


def login_user(db: Session, payload: LoginRequest, *, trace_id: str | None = None) -> tuple[str, User, UserProfile]:
    """Authenticate an existing interactive user using constant-time Argon2id verification."""
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None or user.is_eval_user or not verify_password(payload.password, user.password_hash):
        db.add(
            AuditLog(
                user_id=user.id if user is not None else None,
                action="auth.login",
                resource_type="user",
                resource_id=str(user.id) if user is not None else None,
                outcome="deny",
                metadata_={},
                trace_id=trace_id,
            )
        )
        db.commit()
        raise AppError("INVALID_CREDENTIALS", "Invalid email or password.", status_code=401)

    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is None:
        raise AppError("PROFILE_NOT_FOUND", "User profile is missing.", status_code=500)

    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            outcome="allow",
            metadata_={},
            trace_id=trace_id,
        )
    )
    db.commit()

    token = create_access_token(user.id, is_eval_user=False)
    return token, user, profile


def mint_eval_token(db: Session, payload: EvalTokenRequest, *, trace_id: str | None = None) -> str:
    """Create a fresh isolated eval user with exact supplied profile and return a Bearer JWT.

    Never invents a street address; default_address_id remains NULL so ETA uses
    the deterministic city-centroid fallback. Enforces configured eval-user cap.
    """
    enforce_eval_user_cap(db)

    unique_id = uuid.uuid4()
    user = User(
        id=unique_id,
        email=f"eval_{unique_id.hex}@twiggy.local",
        password_hash=hash_unusable_password(),
        full_name="Evaluation User",
        is_eval_user=True,
    )
    db.add(user)
    db.flush()

    budget_inr = int(round(payload.budget)) if payload.budget is not None else None
    profile = UserProfile(
        user_id=user.id,
        diet=payload.diet,
        allergens=list(payload.allergens),
        city=payload.city,
        budget_inr=budget_inr,
        default_address_id=None,
    )
    db.add(profile)

    db.add(
        AuditLog(
            user_id=user.id,
            action="eval_token.mint",
            resource_type="user",
            resource_id=str(user.id),
            outcome="allow",
            metadata_={
                "diet": payload.diet.value,
                "city": payload.city,
                "allergens_count": len(payload.allergens),
                "has_budget": budget_inr is not None,
            },
            trace_id=trace_id,
        )
    )
    db.commit()

    return create_access_token(user.id, is_eval_user=True)


def revoke_token(
    db: Session,
    user: User,
    claims: dict[str, Any],
    *,
    trace_id: str | None = None,
) -> None:
    """Revoke the current JWT by storing its jti (never the raw access token).

    Also performs opportunistic cleanup of already-expired revocation entries.
    """
    jti = str(claims["jti"]).strip()
    expires_at = datetime.fromtimestamp(int(claims["exp"]), tz=UTC)
    now = datetime.now(UTC)

    stmt = (
        pg_insert(RevokedToken)
        .values(jti=jti, user_id=user.id, expires_at=expires_at)
        .on_conflict_do_nothing(index_elements=[RevokedToken.jti])
    )
    db.execute(stmt)
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.logout",
            resource_type="token",
            resource_id=jti,
            outcome="allow",
            metadata_={"is_eval_user": user.is_eval_user},
            trace_id=trace_id,
        )
    )
    db.commit()
