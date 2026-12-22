"""Deterministic integer-INR budget policy engine (Stage 8.3).

Pure, synchronous, LLM-free budget evaluation reusable across catalogue, cart,
future order preview/placement (Stage 9), and MCP services.

Key invariants:
- profile.budget_inr is a SOFT recommendation preference; it never hard-blocks ordering.
- explicit_max_budget_inr is a HARD user-requested spending limit validated against
  the complete server-calculated grand_total_inr (subtotal + fees + taxes).
- HIGH_VALUE_THRESHOLD_INR = 2000: orders strictly greater than Rs. 2,000 require
  server-verifiable high-value approval (never an LLM-supplied boolean).
- Integer INR arithmetic only; booleans, floats, and negative amounts are rejected.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.constants import ConfirmationStatus
from app.core.errors import AppError
from app.db.models import HighValueApproval
from app.services.pricing_service import CartPricingResult

HIGH_VALUE_THRESHOLD_INR = 2000


def _validate_non_negative_inr(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AppError(
            "INVALID_MONETARY_AMOUNT",
            f"{field_name} must be an integer INR amount.",
            status_code=422,
            details={"field": field_name, "value": repr(value)},
        )
    if value < 0:
        raise AppError(
            "INVALID_MONETARY_AMOUNT",
            f"{field_name} must be non-negative.",
            status_code=422,
            details={"field": field_name, "value": value},
        )
    return value


def requires_high_value_approval(grand_total_inr: int) -> bool:
    """Return True strictly when grand_total_inr > 2000 INR."""
    total = _validate_non_negative_inr(grand_total_inr, field_name="grand_total_inr")
    return total > HIGH_VALUE_THRESHOLD_INR


@dataclass(frozen=True)
class BudgetEvaluation:
    grand_total_inr: int
    profile_budget_inr: int | None
    explicit_max_budget_inr: int | None
    within_profile_budget: bool | None
    within_explicit_max_budget: bool | None
    requires_high_value_approval: bool
    allowed: bool
    reasons: list[str]


def evaluate_budget_policy(
    *,
    grand_total_inr: int,
    profile_budget_inr: int | None = None,
    explicit_max_budget_inr: int | None = None,
) -> BudgetEvaluation:
    """Evaluate a server-calculated payable total against soft and hard budget rules."""
    total = _validate_non_negative_inr(grand_total_inr, field_name="grand_total_inr")
    prof_budget = (
        _validate_non_negative_inr(profile_budget_inr, field_name="profile_budget_inr")
        if profile_budget_inr is not None
        else None
    )
    explicit_max = (
        _validate_non_negative_inr(explicit_max_budget_inr, field_name="explicit_max_budget_inr")
        if explicit_max_budget_inr is not None
        else None
    )

    within_profile = (total <= prof_budget) if prof_budget is not None else None
    within_explicit = (total <= explicit_max) if explicit_max is not None else None
    needs_hv = total > HIGH_VALUE_THRESHOLD_INR

    reasons: list[str] = []
    if within_profile is False:
        reasons.append("exceeds_soft_profile_budget")
    if within_explicit is False:
        reasons.append("exceeds_explicit_max_budget")
    if needs_hv:
        reasons.append("requires_high_value_approval")

    # Only an explicit user spending limit hard-blocks budget evaluation.
    # profile.budget_inr is a soft preference and never hard-blocks ordering.
    allowed = within_explicit is not False

    return BudgetEvaluation(
        grand_total_inr=total,
        profile_budget_inr=prof_budget,
        explicit_max_budget_inr=explicit_max,
        within_profile_budget=within_profile,
        within_explicit_max_budget=within_explicit,
        requires_high_value_approval=needs_hv,
        allowed=allowed,
        reasons=reasons,
    )


def evaluate_cart_budget(
    pricing: CartPricingResult,
    *,
    profile_budget_inr: int | None = None,
    explicit_max_budget_inr: int | None = None,
) -> BudgetEvaluation:
    """Evaluate authoritative CartPricingResult.grand_total_inr without duplicating math."""
    return evaluate_budget_policy(
        grand_total_inr=pricing.grand_total_inr,
        profile_budget_inr=profile_budget_inr,
        explicit_max_budget_inr=explicit_max_budget_inr,
    )


def assert_explicit_max_budget(
    *,
    grand_total_inr: int,
    profile_budget_inr: int | None = None,
    explicit_max_budget_inr: int | None = None,
) -> BudgetEvaluation:
    """Raise 422 BUDGET_EXCEEDED if grand_total_inr exceeds explicit_max_budget_inr."""
    evaluation = evaluate_budget_policy(
        grand_total_inr=grand_total_inr,
        profile_budget_inr=profile_budget_inr,
        explicit_max_budget_inr=explicit_max_budget_inr,
    )
    if not evaluation.allowed:
        raise AppError(
            "BUDGET_EXCEEDED",
            f"Order total Rs. {evaluation.grand_total_inr} exceeds explicit budget limit Rs. {evaluation.explicit_max_budget_inr}.",
            status_code=422,
            details={
                "grand_total_inr": evaluation.grand_total_inr,
                "explicit_max_budget_inr": evaluation.explicit_max_budget_inr,
                "reasons": evaluation.reasons,
            },
        )
    return evaluation


def validate_high_value_approval_binding(
    approval: HighValueApproval | None,
    *,
    user_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    cart_version: int,
    grand_total_inr: int,
    now: datetime | None = None,
) -> None:
    """Validate that a persisted HighValueApproval binds cleanly to the pending order.

    Intended for reuse by Stage 9 order placement. Does NOT issue or consume tokens.
    """
    if not requires_high_value_approval(grand_total_inr):
        return
    if approval is None:
        raise AppError(
            "HIGH_VALUE_APPROVAL_REQUIRED",
            f"Orders above Rs. {HIGH_VALUE_THRESHOLD_INR} require explicit server-verifiable high-value approval.",
            status_code=422,
            details={"grand_total_inr": grand_total_inr, "threshold_inr": HIGH_VALUE_THRESHOLD_INR},
        )
    if approval.user_id != user_id:
        raise AppError("FORBIDDEN", "High-value approval does not belong to the authenticated user.", status_code=403)
    if approval.confirmation_id != confirmation_id:
        raise AppError(
            "HIGH_VALUE_APPROVAL_MISMATCH",
            "High-value approval does not match this order confirmation.",
            status_code=409,
        )
    if approval.status != ConfirmationStatus.PENDING:
        raise AppError(
            "HIGH_VALUE_APPROVAL_INVALID",
            f"High-value approval is no longer pending (status={approval.status.value}).",
            status_code=409,
        )
    if approval.cart_version != cart_version:
        raise AppError(
            "HIGH_VALUE_APPROVAL_STALE",
            "Cart changed after high-value approval was issued.",
            status_code=409,
            details={"approved_cart_version": approval.cart_version, "current_cart_version": cart_version},
        )
    if approval.approved_total_inr != grand_total_inr:
        raise AppError(
            "HIGH_VALUE_APPROVAL_STALE",
            "Order total changed after high-value approval was issued.",
            status_code=409,
            details={"approved_total_inr": approval.approved_total_inr, "current_total_inr": grand_total_inr},
        )
    eval_now = now if now is not None else datetime.now(UTC)
    if eval_now.tzinfo is None or eval_now.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")
    if approval.expires_at <= eval_now:
        raise AppError(
            "HIGH_VALUE_APPROVAL_EXPIRED",
            "High-value approval has expired.",
            status_code=409,
        )
