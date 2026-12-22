"""Deterministic allergen safety policy engine (Stage 8.2).

Pure, synchronous, LLM-free allergen safety rules reusable across catalogue,
cart, future order preview/placement, and MCP services.

Reuses canonical alias normalization from app.core.allergens (no duplicate alias tables).
Never treats an empty dish allergen list as proof that a dish is allergen-free.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.core.allergens import normalize_allergens
from app.core.errors import AppError

FISH_NAME_RE = re.compile(r"\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b", re.IGNORECASE)
BHEL_PURI_RE = re.compile(r"\bbhel puri\b", re.IGNORECASE)

EMPTY_ALLERGEN_NOTE = "No allergens listed in source dataset; not verified allergen-free."

AllergenMetadataStatus = Literal["listed", "unknown_empty"]
AllergenStatus = Literal["safe", "blocked", "uncertain"]


@dataclass(frozen=True)
class AllergenEvaluation:
    metadata_status: AllergenMetadataStatus
    metadata_note: str | None
    status: AllergenStatus
    blocked_reasons: list[str]
    uncertain_reasons: list[str]
    reasons: list[str]
    normalized_dish_allergens: list[str]
    normalized_excluded_allergens: list[str]
    requires_acknowledgement: bool


def evaluate_allergen_compatibility(
    *,
    dish_name: str,
    dish_allergens: list[str],
    excluded_allergens: list[str] | None = None,
) -> AllergenEvaluation:
    """Evaluate a dish deterministically against conservative allergen rules.

    Decision rules:
    - Empty dish allergen metadata -> metadata_status='unknown_empty' with EMPTY_ALLERGEN_NOTE.
    - Declared allergen overlap -> status='blocked' (hard block, never overridable).
    - Fish-name heuristic match when 'fish' is excluded -> status='blocked' (hard block).
    - Bhel Puri name match when 'gluten' is excluded -> status='uncertain' (requires ack).
    - Empty dish allergen metadata when excluded_allergens is non-empty -> status='uncertain'
      (fail closed; requires explicit acknowledgement, never reported as safe).
    """
    normalized_dish = normalize_allergens(dish_allergens) if dish_allergens else []
    normalized_excluded = normalize_allergens(excluded_allergens) if excluded_allergens else []
    excluded_set = set(normalized_excluded)

    if not normalized_dish:
        meta_status: AllergenMetadataStatus = "unknown_empty"
        meta_note: str | None = EMPTY_ALLERGEN_NOTE
    else:
        meta_status = "listed"
        meta_note = None

    blocked_reasons: list[str] = []
    uncertain_reasons: list[str] = []

    overlap = sorted(excluded_set.intersection(normalized_dish))
    for allergen in overlap:
        blocked_reasons.append(f"allergen_tag:{allergen}")

    # Conservative Stage 0 hazard rule: 93 fish-named dishes lack a 'fish' tag in v1 dataset.
    if "fish" in excluded_set and FISH_NAME_RE.search(dish_name):
        blocked_reasons.append("fish_name_heuristic_missing_tag")

    # Stage 0 uncertainty rule: 64 Bhel Puri dishes lack 'gluten' tag (uncertain street-food toppings).
    if "gluten" in excluded_set and BHEL_PURI_RE.search(dish_name):
        uncertain_reasons.append("uncertain_gluten_street_food")

    # Fail closed: empty allergen metadata is NOT proof that a dish is allergen-free.
    if meta_status == "unknown_empty" and excluded_set:
        uncertain_reasons.append("unknown_empty_allergen_metadata")

    all_reasons = blocked_reasons + uncertain_reasons
    if blocked_reasons:
        status: AllergenStatus = "blocked"
    elif uncertain_reasons:
        status = "uncertain"
    else:
        status = "safe"

    return AllergenEvaluation(
        metadata_status=meta_status,
        metadata_note=meta_note,
        status=status,
        blocked_reasons=blocked_reasons,
        uncertain_reasons=uncertain_reasons,
        reasons=all_reasons,
        normalized_dish_allergens=normalized_dish,
        normalized_excluded_allergens=normalized_excluded,
        requires_acknowledgement=(status == "uncertain"),
    )


def assert_allergen_compatibility(
    *,
    dish_id: str,
    dish_name: str,
    dish_allergens: list[str],
    excluded_allergens: list[str] | None,
    acknowledge_uncertain_allergen: bool = False,
) -> AllergenEvaluation:
    """Enforce allergen safety rules, raising canonical 422 AppErrors on violations.

    Declared allergen conflicts and fish-name hard blocks CANNOT be bypassed by
    acknowledge_uncertain_allergen=True.
    """
    evaluation = evaluate_allergen_compatibility(
        dish_name=dish_name,
        dish_allergens=dish_allergens,
        excluded_allergens=excluded_allergens,
    )
    if evaluation.status == "blocked":
        raise AppError(
            "ALLERGEN_VIOLATION",
            f"Dish {dish_name!r} conflicts with your allergen restrictions.",
            status_code=422,
            details={"dish_id": dish_id, "reasons": evaluation.reasons},
        )
    if evaluation.status == "uncertain" and not acknowledge_uncertain_allergen:
        raise AppError(
            "UNCERTAIN_ALLERGEN_ACK_REQUIRED",
            f"Dish {dish_name!r} has uncertain allergen metadata for your profile; explicit acknowledgement is required.",
            status_code=422,
            details={"dish_id": dish_id, "reasons": evaluation.reasons},
        )
    return evaluation
