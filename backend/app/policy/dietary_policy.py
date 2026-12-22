"""Deterministic dietary policy engine (Stage 8.1).

Pure, LLM-free dietary compatibility rules reusable across catalogue, cart,
future order preview/placement, and MCP services.

Exact mappings:
- veg:        only veg_type='veg'
- jain:       only veg_type='veg' AND jain_friendly=True (never inferred)
- eggetarian: veg_type='veg' or veg_type='egg'
- nonveg:     veg_type='veg', 'egg', or 'nonveg'
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.constants import DishVegType, ProfileDiet
from app.core.errors import AppError

_ALLOWED_VEG_TYPES: dict[ProfileDiet, frozenset[DishVegType]] = {
    ProfileDiet.VEG: frozenset({DishVegType.VEG}),
    ProfileDiet.JAIN: frozenset({DishVegType.VEG}),
    ProfileDiet.EGGETARIAN: frozenset({DishVegType.VEG, DishVegType.EGG}),
    ProfileDiet.NONVEG: frozenset({DishVegType.VEG, DishVegType.EGG, DishVegType.NONVEG}),
}


@dataclass(frozen=True)
class DietaryEvaluation:
    allowed: bool
    profile_diet: ProfileDiet | None
    dish_veg_type: DishVegType
    jain_friendly: bool
    reason: str | None = None


def allowed_veg_types_for_diet(diet: ProfileDiet) -> set[DishVegType]:
    """Return allowed dataset DishVegType values for a validated ProfileDiet.

    Raises ValueError on invalid or unknown diet values; never widens permissions.
    """
    if not isinstance(diet, ProfileDiet) or diet not in _ALLOWED_VEG_TYPES:
        raise ValueError(f"Invalid or unsupported profile diet: {diet!r}.")
    return set(_ALLOWED_VEG_TYPES[diet])


def dish_matches_profile_diet(veg_type: DishVegType, jain_friendly: bool, diet: ProfileDiet) -> bool:
    """Strictly check dish compatibility with ProfileDiet (never infer Jain from name or veg)."""
    if not isinstance(veg_type, DishVegType):
        raise ValueError(f"Invalid or unsupported dish veg_type: {veg_type!r}.")
    if veg_type not in allowed_veg_types_for_diet(diet):
        return False
    if diet == ProfileDiet.JAIN and not bool(jain_friendly):
        return False
    return True


def evaluate_dietary_compatibility(
    *,
    veg_type: DishVegType,
    jain_friendly: bool,
    profile_diet: ProfileDiet | None,
) -> DietaryEvaluation:
    """Evaluate a dish against an optional ProfileDiet without raising AppError."""
    if profile_diet is None:
        if not isinstance(veg_type, DishVegType):
            raise ValueError(f"Invalid or unsupported dish veg_type: {veg_type!r}.")
        return DietaryEvaluation(
            allowed=True,
            profile_diet=None,
            dish_veg_type=veg_type,
            jain_friendly=bool(jain_friendly),
            reason=None,
        )

    if dish_matches_profile_diet(veg_type, jain_friendly, profile_diet):
        return DietaryEvaluation(
            allowed=True,
            profile_diet=profile_diet,
            dish_veg_type=veg_type,
            jain_friendly=bool(jain_friendly),
            reason=None,
        )

    return DietaryEvaluation(
        allowed=False,
        profile_diet=profile_diet,
        dish_veg_type=veg_type,
        jain_friendly=bool(jain_friendly),
        reason=f"diet_violation:{profile_diet.value}",
    )


def assert_dietary_compatibility(
    *,
    veg_type: DishVegType,
    jain_friendly: bool,
    profile_diet: ProfileDiet,
    dish_id: str,
    dish_name: str,
) -> None:
    """Raise canonical 422 DIET_VIOLATION if the dish is incompatible with profile_diet."""
    evaluation = evaluate_dietary_compatibility(
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        profile_diet=profile_diet,
    )
    if not evaluation.allowed:
        raise AppError(
            "DIET_VIOLATION",
            f"Dish {dish_name!r} does not match your {profile_diet.value} dietary profile.",
            status_code=422,
            details={"dish_id": dish_id, "reasons": [evaluation.reason]},
        )
