"""Pure deterministic dietary, allergen, fish-name, and uncertainty safety rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.core.allergens import normalize_allergens
from app.core.constants import DishVegType, ProfileDiet
from app.policy.dietary_policy import (
    allowed_veg_types_for_diet as allowed_veg_types_for_diet,
)
from app.policy.dietary_policy import (
    dish_matches_profile_diet as dish_matches_profile_diet,
)
from app.policy.dietary_policy import (
    evaluate_dietary_compatibility,
)

FISH_NAME_RE = re.compile(r"\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b", re.IGNORECASE)
BHEL_PURI_RE = re.compile(r"\bbhel puri\b", re.IGNORECASE)

EMPTY_ALLERGEN_NOTE = "No allergens listed in source dataset; not verified allergen-free."

SafetyStatus = Literal["safe", "blocked", "uncertain"]
AllergenMetadataStatus = Literal["listed", "unknown_empty"]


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
    normalized_dish_allergens = normalize_allergens(dish_allergens) if dish_allergens else []
    normalized_excluded = set(normalize_allergens(excluded_allergens)) if excluded_allergens else set()

    if not normalized_dish_allergens:
        meta_status: AllergenMetadataStatus = "unknown_empty"
        meta_note: str | None = EMPTY_ALLERGEN_NOTE
    else:
        meta_status = "listed"
        meta_note = None

    blocked_reasons: list[str] = []
    uncertain_reasons: list[str] = []

    diet_eval = evaluate_dietary_compatibility(
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        profile_diet=profile_diet,
    )
    if not diet_eval.allowed and diet_eval.reason is not None:
        blocked_reasons.append(diet_eval.reason)

    overlap = sorted(normalized_excluded.intersection(normalized_dish_allergens))
    for allergen in overlap:
        blocked_reasons.append(f"allergen_tag:{allergen}")

    # Conservative Stage 0 hazard rule: 93 fish-named dishes lack a 'fish' tag in v1 dataset.
    if "fish" in normalized_excluded and FISH_NAME_RE.search(dish_name):
        blocked_reasons.append("fish_name_heuristic_missing_tag")

    # Stage 0 uncertainty rule: 64 Bhel Puri dishes lack 'gluten' tag (uncertain street-food toppings).
    if "gluten" in normalized_excluded and BHEL_PURI_RE.search(dish_name):
        uncertain_reasons.append("uncertain_gluten_street_food")

    if blocked_reasons:
        return DishSafetyEvaluation(
            allergen_metadata_status=meta_status,
            allergen_metadata_note=meta_note,
            safety_status="blocked",
            safety_reasons=blocked_reasons + uncertain_reasons,
        )
    if uncertain_reasons:
        return DishSafetyEvaluation(
            allergen_metadata_status=meta_status,
            allergen_metadata_note=meta_note,
            safety_status="uncertain",
            safety_reasons=uncertain_reasons,
        )
    return DishSafetyEvaluation(
        allergen_metadata_status=meta_status,
        allergen_metadata_note=meta_note,
        safety_status="safe",
        safety_reasons=[],
    )
