"""Centralized deterministic policy engine (Stage 8.6 — M5).

Orchestrates the five independent Stage 8 policy modules without duplicating
their business rules or introducing any LLM dependency:
- dietary_policy.py (Stage 8.1)
- allergen_policy.py (Stage 8.2, fail-closed on unknown_empty when user has allergens)
- budget_policy.py (Stage 8.3, integer-INR soft vs hard limits, >2000 INR threshold)
- trust_policy.py (Stage 8.4, omits untrusted restaurant descriptions)
- authorization_policy.py (Stage 8.5, server-side authenticated identity ownership)

Does NOT issue/consume high-value approval tokens or implement Stage 9 order lifecycle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.errors import AppError
from app.db.models import Cart, Dish, Restaurant, User, UserProfile
from app.policy.allergen_policy import AllergenEvaluation, evaluate_allergen_compatibility
from app.policy.authorization_policy import assert_cart_owner, assert_profile_owner
from app.policy.budget_policy import BudgetEvaluation, evaluate_cart_budget
from app.policy.dietary_policy import DietaryEvaluation, evaluate_dietary_compatibility
from app.policy.trust_policy import project_restaurant_for_mcp
from app.services.pricing_service import CartPricingResult

ViolationCategory = Literal["diet", "allergen", "allergen_uncertain", "budget"]


@dataclass(frozen=True)
class PolicyViolation:
    category: ViolationCategory
    code: str
    message: str
    dish_id: str | None
    restaurant_id: str | None
    reasons: list[str]


@dataclass(frozen=True)
class PolicyItemDecision:
    dish_id: str
    restaurant_id: str
    dish_name: str
    allowed: bool
    dietary: DietaryEvaluation
    allergen: AllergenEvaluation
    violations: list[PolicyViolation]
    warnings: list[str]


@dataclass(frozen=True)
class PolicyEvaluationResult:
    allowed: bool
    violations: list[PolicyViolation]
    warnings: list[str]
    requires_high_value_approval: bool
    budget: BudgetEvaluation | None
    items: list[PolicyItemDecision]


def evaluate_dish_policy(
    *,
    dish: Dish,
    restaurant: Restaurant,
    profile: UserProfile,
    current_user: User | None = None,
    acknowledge_uncertain_allergen: bool = False,
) -> PolicyItemDecision:
    """Evaluate a single dish against dietary, allergen, trust, and optional ownership policies.

    Never reads or trusts restaurant.description (projects structured fields via trust_policy).
    acknowledge_uncertain_allergen=True only permits allergen_uncertain cases; it never
    bypasses hard allergen conflicts, fish-name heuristics, or dietary violations.
    """
    if current_user is not None:
        assert_profile_owner(profile, current_user)

    # Structural trust isolation: only validated non-free-text fields are consumed.
    trusted_rest = project_restaurant_for_mcp(restaurant)

    allergen_eval = evaluate_allergen_compatibility(
        dish_name=dish.name,
        dish_allergens=list(dish.allergens),
        excluded_allergens=list(profile.allergens),
    )
    dietary_eval = evaluate_dietary_compatibility(
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        profile_diet=profile.diet,
    )

    violations: list[PolicyViolation] = []
    warnings: list[str] = []

    if allergen_eval.status == "blocked":
        violations.append(
            PolicyViolation(
                category="allergen",
                code="ALLERGEN_VIOLATION",
                message=f"Dish {dish.name!r} conflicts with your allergen restrictions.",
                dish_id=dish.id,
                restaurant_id=trusted_rest.id,
                reasons=list(allergen_eval.blocked_reasons),
            )
        )
    elif allergen_eval.status == "uncertain":
        if acknowledge_uncertain_allergen:
            warnings.extend(allergen_eval.uncertain_reasons)
        else:
            violations.append(
                PolicyViolation(
                    category="allergen_uncertain",
                    code="UNCERTAIN_ALLERGEN_ACK_REQUIRED",
                    message=(
                        f"Dish {dish.name!r} has uncertain allergen metadata for your profile; "
                        "explicit acknowledgement is required."
                    ),
                    dish_id=dish.id,
                    restaurant_id=trusted_rest.id,
                    reasons=list(allergen_eval.uncertain_reasons),
                )
            )

    if not dietary_eval.allowed and dietary_eval.reason is not None:
        violations.append(
            PolicyViolation(
                category="diet",
                code="DIET_VIOLATION",
                message=f"Dish {dish.name!r} does not match your {profile.diet.value} dietary profile.",
                dish_id=dish.id,
                restaurant_id=trusted_rest.id,
                reasons=[dietary_eval.reason],
            )
        )

    if allergen_eval.metadata_status == "unknown_empty" and allergen_eval.metadata_note is not None:
        if allergen_eval.metadata_note not in warnings:
            warnings.append(allergen_eval.metadata_note)

    return PolicyItemDecision(
        dish_id=dish.id,
        restaurant_id=trusted_rest.id,
        dish_name=dish.name,
        allowed=not violations,
        dietary=dietary_eval,
        allergen=allergen_eval,
        violations=violations,
        warnings=warnings,
    )


def _raise_for_violations(violations: list[PolicyViolation]) -> None:
    """Raise the canonical AppError following strict safety precedence."""
    precedence: tuple[ViolationCategory, ...] = ("allergen", "diet", "allergen_uncertain", "budget")
    for category in precedence:
        for v in violations:
            if v.category == category:
                details: dict[str, object] = {"reasons": v.reasons}
                if v.dish_id is not None:
                    details["dish_id"] = v.dish_id
                if v.restaurant_id is not None:
                    details["restaurant_id"] = v.restaurant_id
                raise AppError(v.code, v.message, status_code=422, details=details)


def assert_dish_policy(
    *,
    dish: Dish,
    restaurant: Restaurant,
    profile: UserProfile,
    current_user: User | None = None,
    acknowledge_uncertain_allergen: bool = False,
) -> PolicyItemDecision:
    """Evaluate a single dish and raise canonical 422 AppError on any violation."""
    decision = evaluate_dish_policy(
        dish=dish,
        restaurant=restaurant,
        profile=profile,
        current_user=current_user,
        acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
    )
    if not decision.allowed:
        _raise_for_violations(decision.violations)
    return decision


def evaluate_cart_policies(
    *,
    cart: Cart,
    items_with_dishes: list[tuple[Dish, Restaurant]],
    profile: UserProfile,
    current_user: User,
    pricing: CartPricingResult,
    explicit_max_budget_inr: int | None = None,
    acknowledge_uncertain_allergen: bool = False,
) -> PolicyEvaluationResult:
    """Evaluate every cart item deterministically (dish.id ASC) plus cart-level budget rules.

    Does NOT short-circuit on the first violation; reports all applicable violations.
    Enforces strict cart and profile ownership using the authenticated server-side User.
    """
    assert_cart_owner(cart, current_user)
    assert_profile_owner(profile, current_user)

    ordered_pairs = sorted(items_with_dishes, key=lambda pair: (pair[0].id, pair[1].id))

    item_decisions: list[PolicyItemDecision] = []
    violations: list[PolicyViolation] = []
    warnings: list[str] = []

    for dish, rest in ordered_pairs:
        decision = evaluate_dish_policy(
            dish=dish,
            restaurant=rest,
            profile=profile,
            current_user=None,  # already verified above
            acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
        )
        item_decisions.append(decision)
        violations.extend(decision.violations)
        warnings.extend(decision.warnings)

    budget_eval = evaluate_cart_budget(
        pricing,
        profile_budget_inr=profile.budget_inr,
        explicit_max_budget_inr=explicit_max_budget_inr,
    )
    if budget_eval.within_profile_budget is False:
        warnings.append("exceeds_soft_profile_budget")
    if budget_eval.requires_high_value_approval:
        warnings.append("requires_high_value_approval")
    if not budget_eval.allowed:
        violations.append(
            PolicyViolation(
                category="budget",
                code="BUDGET_EXCEEDED",
                message=(
                    f"Order total Rs. {budget_eval.grand_total_inr} exceeds explicit budget limit "
                    f"Rs. {budget_eval.explicit_max_budget_inr}."
                ),
                dish_id=None,
                restaurant_id=cart.restaurant_id,
                reasons=list(budget_eval.reasons),
            )
        )

    return PolicyEvaluationResult(
        allowed=not violations,
        violations=violations,
        warnings=warnings,
        requires_high_value_approval=budget_eval.requires_high_value_approval,
        budget=budget_eval,
        items=item_decisions,
    )


def assert_cart_policies(
    *,
    cart: Cart,
    items_with_dishes: list[tuple[Dish, Restaurant]],
    profile: UserProfile,
    current_user: User,
    pricing: CartPricingResult,
    explicit_max_budget_inr: int | None = None,
    acknowledge_uncertain_allergen: bool = False,
) -> PolicyEvaluationResult:
    """Evaluate all cart policies and raise canonical 422 AppError on any violation."""
    result = evaluate_cart_policies(
        cart=cart,
        items_with_dishes=items_with_dishes,
        profile=profile,
        current_user=current_user,
        pricing=pricing,
        explicit_max_budget_inr=explicit_max_budget_inr,
        acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
    )
    if not result.allowed:
        _raise_for_violations(result.violations)
    return result
