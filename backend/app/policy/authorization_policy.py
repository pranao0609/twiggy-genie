"""Centralized authorization and resource-ownership policy engine (Stage 8.5).

Pure, deterministic, LLM-free ownership rules built strictly on top of the
authenticated server-side User identity produced by app.auth.dependencies.

Never trust a client-supplied or LLM-supplied user_id for authorization decisions.
Future Stage 9 order ownership checks should reuse assert_resource_owner().
"""

from __future__ import annotations

import uuid

from app.core.errors import AppError
from app.db.models import Address, Cart, User, UserProfile


def assert_authenticated_user_active(user: User) -> None:
    """Reject inactive user accounts with 401 UNAUTHORIZED."""
    if not user.is_active:
        raise AppError(
            "UNAUTHORIZED",
            "Authenticated user account not found or inactive.",
            status_code=401,
        )


def assert_resource_owner(
    resource_user_id: uuid.UUID,
    current_user_id: uuid.UUID,
    *,
    resource_type: str = "resource",
    message: str | None = None,
) -> None:
    """Enforce strict single-user resource ownership with 403 FORBIDDEN."""
    if resource_user_id != current_user_id:
        raise AppError(
            "FORBIDDEN",
            message or f"You do not have permission to access this {resource_type}.",
            status_code=403,
        )


def assert_cart_owner(cart: Cart, current_user: User) -> None:
    """Enforce that the authenticated active user owns the cart."""
    assert_authenticated_user_active(current_user)
    assert_resource_owner(
        cart.user_id,
        current_user.id,
        resource_type="cart",
    )


def assert_profile_owner(profile: UserProfile, current_user: User) -> None:
    """Enforce that the authenticated active user owns the profile."""
    assert_authenticated_user_active(current_user)
    assert_resource_owner(
        profile.user_id,
        current_user.id,
        resource_type="profile",
    )


def assert_address_owner(
    address: Address | None,
    current_user: User,
    *,
    message: str | None = None,
) -> None:
    """Enforce that the referenced address exists and belongs to the authenticated active user."""
    assert_authenticated_user_active(current_user)
    if address is None:
        raise AppError(
            "FORBIDDEN",
            message or "Address must belong to the authenticated user.",
            status_code=403,
        )
    assert_resource_owner(
        address.user_id,
        current_user.id,
        resource_type="address",
        message=message,
    )
