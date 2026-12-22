"""Backward-compatible safety facade combining dietary and allergen policy modules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.constants import DishVegType, ProfileDiet
from app.policy.allergen_policy import (
    BHEL_PURI_RE as BHEL_PURI_RE,
)
from app.policy.allergen_policy import (
    EMPTY_ALLERGEN_NOTE as EMPTY_ALLERGEN_NOTE,
)
from app.policy.allergen_policy import (
    FISH_NAME_RE as FISH_NAME_RE,
)
from app.policy.allergen_policy import (
    AllergenMetadataStatus as AllergenMetadataStatus,
)
from app.policy.allergen_policy import (
    evaluate_allergen_compatibility,
)
from app.policy.dietary_policy import (
    allowed_veg_types_for_diet as allowed_veg_types_for_diet,
)
from app.policy.dietary_policy import (
    dish_matches_profile_diet as dish_matches_profile_diet,
)
from app.policy.dietary_policy import (
    evaluate_dietary_compatibility,
)

SafetyStatus = Literal["safe", "blocked", "uncertain"]


@dataclass(frozen=True)
class DishSafetyEvaluation:
    allergen_metadata_status: AllergenMetadataStatus
    allergen_metadata_note: str | None
    safety_status: SafetyStatus
    safety_reasons: list[str]


def evaluate_dish_safety(
    *,
    dish_name: str,
    veg_type: DishVegType,
    jain_friendly: bool,
    dish_allergens: list[str],
    profile_diet: ProfileDiet | None = None,
    excluded_allergens: list[str] | None = None,
) -> DishSafetyEvaluation:
    """Evaluate a dish deterministically against dietary and conservative allergen rules."""
    diet_eval = evaluate_dietary_compatibility(
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        profile_diet=profile_diet,
    )
    allergen_eval = evaluate_allergen_compatibility(
        dish_name=dish_name,
        dish_allergens=dish_allergens,
        excluded_allergens=excluded_allergens,
    )

    blocked_reasons: list[str] = []
    if not diet_eval.allowed and diet_eval.reason is not None:
        blocked_reasons.append(diet_eval.reason)
    blocked_reasons.extend(allergen_eval.blocked_reasons)

    if blocked_reasons:
        return DishSafetyEvaluation(
            allergen_metadata_status=allergen_eval.metadata_status,
            allergen_metadata_note=allergen_eval.metadata_note,
            safety_status="blocked",
            safety_reasons=blocked_reasons + allergen_eval.uncertain_reasons,
        )
    if allergen_eval.uncertain_reasons:
        return DishSafetyEvaluation(
            allergen_metadata_status=allergen_eval.metadata_status,
            allergen_metadata_note=allergen_eval.metadata_note,
            safety_status="uncertain",
            safety_reasons=list(allergen_eval.uncertain_reasons),
        )
    return DishSafetyEvaluation(
        allergen_metadata_status=allergen_eval.metadata_status,
        allergen_metadata_note=allergen_eval.metadata_note,
        safety_status="safe",
        safety_reasons=[],
    )
