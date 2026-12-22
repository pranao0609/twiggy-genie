"""Stage 8.1 tests: Deterministic Dietary Policy Engine & cart PATCH vulnerability fix."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.constants import DishVegType, ProfileDiet
from app.core.errors import AppError
from app.policy.dietary_policy import (
    allowed_veg_types_for_diet,
    assert_dietary_compatibility,
    dish_matches_profile_diet,
    evaluate_dietary_compatibility,
)


def _eval_headers(client: TestClient, *, diet: str = "veg", city: str = "Bengaluru") -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": city, "budget": 500},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_allowed_veg_types_exact_mappings() -> None:
    assert allowed_veg_types_for_diet(ProfileDiet.VEG) == {DishVegType.VEG}
    assert allowed_veg_types_for_diet(ProfileDiet.JAIN) == {DishVegType.VEG}
    assert allowed_veg_types_for_diet(ProfileDiet.EGGETARIAN) == {DishVegType.VEG, DishVegType.EGG}
    assert allowed_veg_types_for_diet(ProfileDiet.NONVEG) == {
        DishVegType.VEG,
        DishVegType.EGG,
        DishVegType.NONVEG,
    }


def test_jain_vs_veg_egg_and_nonveg_compatibility() -> None:
    # veg dish, NOT jain_friendly
    assert dish_matches_profile_diet(DishVegType.VEG, False, ProfileDiet.VEG) is True
    assert dish_matches_profile_diet(DishVegType.VEG, False, ProfileDiet.JAIN) is False
    assert dish_matches_profile_diet(DishVegType.VEG, False, ProfileDiet.EGGETARIAN) is True
    assert dish_matches_profile_diet(DishVegType.VEG, False, ProfileDiet.NONVEG) is True

    # veg dish, jain_friendly=True
    assert dish_matches_profile_diet(DishVegType.VEG, True, ProfileDiet.JAIN) is True

    # egg dish
    assert dish_matches_profile_diet(DishVegType.EGG, False, ProfileDiet.VEG) is False
    assert dish_matches_profile_diet(DishVegType.EGG, True, ProfileDiet.JAIN) is False
    assert dish_matches_profile_diet(DishVegType.EGG, False, ProfileDiet.EGGETARIAN) is True
    assert dish_matches_profile_diet(DishVegType.EGG, False, ProfileDiet.NONVEG) is True

    # nonveg dish
    assert dish_matches_profile_diet(DishVegType.NONVEG, False, ProfileDiet.VEG) is False
    assert dish_matches_profile_diet(DishVegType.NONVEG, True, ProfileDiet.JAIN) is False
    assert dish_matches_profile_diet(DishVegType.NONVEG, False, ProfileDiet.EGGETARIAN) is False
    assert dish_matches_profile_diet(DishVegType.NONVEG, False, ProfileDiet.NONVEG) is True


@pytest.mark.parametrize("bad_diet", ["vegan", "egg", "", None, "keto"])
def test_invalid_diet_values_fail_safely(bad_diet) -> None:
    with pytest.raises(ValueError, match="Invalid or unsupported profile diet"):
        allowed_veg_types_for_diet(bad_diet)  # type: ignore[arg-type]

    if bad_diet is not None:
        with pytest.raises(ValueError, match="Invalid or unsupported profile diet"):
            evaluate_dietary_compatibility(
                veg_type=DishVegType.VEG,
                jain_friendly=True,
                profile_diet=bad_diet,  # type: ignore[arg-type]
            )


def test_assert_dietary_compatibility_raises_canonical_422() -> None:
    with pytest.raises(AppError) as exc_info:
        assert_dietary_compatibility(
            veg_type=DishVegType.VEG,
            jain_friendly=False,
            profile_diet=ProfileDiet.JAIN,
            dish_id="D0001",
            dish_name="Mysore Masala Dosa",
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "DIET_VIOLATION"
    assert exc_info.value.details["dish_id"] == "D0001"


def test_cart_patch_rechecks_diet_after_profile_change_and_rolls_back(client: TestClient) -> None:
    headers = _eval_headers(client, diet="veg", city="Bengaluru")
    other_headers = _eval_headers(client, diet="veg", city="Bengaluru")

    # 1. Add veg (non-Jain) dish D0001 and veg Jain-friendly dish D0005
    a1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    a2 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 1})
    assert a1.status_code == 200 and a2.status_code == 200
    version_before = a2.json()["version"]

    # 2. User changes profile diet to jain
    upd_prof = client.patch("/api/profile", headers=headers, json={"diet": "jain"})
    assert upd_prof.status_code == 200
    assert upd_prof.json()["diet"] == "jain"

    # 3. Attempting to PATCH D0001 (non-Jain) MUST fail with 422 DIET_VIOLATION
    bad_patch = client.patch("/api/cart/items/D0001", headers=headers, json={"quantity": 3})
    assert bad_patch.status_code == 422
    assert bad_patch.json()["error"]["code"] == "DIET_VIOLATION"

    # 4. Verify rollback: quantity and cart version remain unchanged
    cart_after_fail = client.get("/api/cart", headers=headers).json()
    assert cart_after_fail["version"] == version_before
    d1_item = next(i for i in cart_after_fail["items"] if i["dish_id"] == "D0001")
    assert d1_item["quantity"] == 1

    # 5. Client-supplied diet override on PATCH rejected (extra="forbid")
    override = client.patch(
        "/api/cart/items/D0001",
        headers=headers,
        json={"quantity": 2, "diet": "veg"},
    )
    assert override.status_code == 422

    # 6. Under the Stage 8.6 full-cart invariant, PATCHing D0005 is blocked while
    # incompatible D0001 remains in the cart. Removing D0001 allows PATCHing D0005.
    blocked_other = client.patch("/api/cart/items/D0005", headers=headers, json={"quantity": 2})
    assert blocked_other.status_code == 422
    assert blocked_other.json()["error"]["code"] == "DIET_VIOLATION"
    assert client.delete("/api/cart/items/D0001", headers=headers).status_code == 200
    ok_patch = client.patch("/api/cart/items/D0005", headers=headers, json={"quantity": 2})
    assert ok_patch.status_code == 200
    assert ok_patch.json()["version"] == version_before + 2

    # 7. Cross-user isolation remains intact
    assert client.get("/api/cart", headers=other_headers).json()["items"] == []
