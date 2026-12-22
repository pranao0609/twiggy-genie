"""Stage 8.3 tests: Centralized Budget Policy Engine."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.constants import ConfirmationStatus
from app.core.errors import AppError
from app.db.models import Dish, HighValueApproval, OrderConfirmation, Restaurant
from app.policy.budget_policy import (
    HIGH_VALUE_THRESHOLD_INR,
    assert_explicit_max_budget,
    evaluate_budget_policy,
    evaluate_cart_budget,
    requires_high_value_approval,
    validate_high_value_approval_binding,
)
from app.services.pricing_service import compute_cart_pricing


def test_profile_budget_is_soft_preference_only() -> None:
    ev = evaluate_budget_policy(grand_total_inr=800, profile_budget_inr=500, explicit_max_budget_inr=None)
    assert ev.within_profile_budget is False
    assert ev.within_explicit_max_budget is None
    assert ev.allowed is True
    assert "exceeds_soft_profile_budget" in ev.reasons
    assert "exceeds_explicit_max_budget" not in ev.reasons

    # assert_explicit_max_budget must NOT block merely because profile_budget_inr is exceeded
    ok = assert_explicit_max_budget(grand_total_inr=800, profile_budget_inr=500, explicit_max_budget_inr=None)
    assert ok.allowed is True


def test_explicit_max_budget_is_hard_limit_and_distinct_from_profile_budget() -> None:
    # Even if profile_budget_inr is generous, explicit_max_budget_inr hard-blocks
    ev = evaluate_budget_policy(grand_total_inr=600, profile_budget_inr=5000, explicit_max_budget_inr=550)
    assert ev.within_profile_budget is True
    assert ev.within_explicit_max_budget is False
    assert ev.allowed is False
    assert "exceeds_explicit_max_budget" in ev.reasons

    with pytest.raises(AppError) as exc_info:
        assert_explicit_max_budget(grand_total_inr=600, profile_budget_inr=5000, explicit_max_budget_inr=550)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "BUDGET_EXCEEDED"
    assert exc_info.value.details["grand_total_inr"] == 600
    assert exc_info.value.details["explicit_max_budget_inr"] == 550


@pytest.mark.parametrize(
    ("total", "expected"),
    [
        (1999, False),
        (2000, False),
        (2001, True),
        (3430, True),
    ],
)
def test_high_value_approval_threshold_boundaries(total: int, expected: bool) -> None:
    assert HIGH_VALUE_THRESHOLD_INR == 2000
    assert requires_high_value_approval(total) is expected
    ev = evaluate_budget_policy(grand_total_inr=total, profile_budget_inr=10000)
    assert ev.requires_high_value_approval is expected
    if expected:
        assert "requires_high_value_approval" in ev.reasons


def test_full_cart_total_includes_fees_and_taxes() -> None:
    # Subtotal = 1900 (<= 2000), but fee 50 + tax 95 (5%) = 2045 (> 2000)
    pricing = compute_cart_pricing(
        [("D0001", "Test Dish", 950, 950, 2)],
        delivery_fee_inr=50,
        tax_rate_bps=500,
    )
    assert pricing.subtotal_inr == 1900
    assert pricing.delivery_fee_inr == 50
    assert pricing.tax_inr == 95
    assert pricing.grand_total_inr == 2045

    ev = evaluate_cart_budget(pricing, explicit_max_budget_inr=2000)
    assert ev.grand_total_inr == 2045
    assert ev.allowed is False
    assert ev.requires_high_value_approval is True


def test_client_supplied_totals_cannot_override_server_pricing(client: TestClient) -> None:
    tok = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    r = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 2, "subtotal_inr": 1, "grand_total_inr": 1},
    )
    # Extra unknown client-supplied monetary fields are rejected strictly by Pydantic
    assert r.status_code == 422


@pytest.mark.parametrize("bad_value", [-1, -500, 100.5, True, "500"])
def test_invalid_and_negative_monetary_values_rejected(bad_value: object) -> None:
    with pytest.raises(AppError) as exc_info:
        requires_high_value_approval(bad_value)  # type: ignore[arg-type]
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "INVALID_MONETARY_AMOUNT"


def test_high_value_approval_binding_and_price_drift_invalidation(
    client: TestClient,
    db_session: Session,
) -> None:
    # Use verified Stage 0 high-value scenario: Hyderabad R004, D0076 Paneer Biryani x10 = 3430 INR
    d76 = db_session.get(Dish, "D0076")
    assert d76 is not None
    r4 = db_session.get(Restaurant, d76.restaurant_id)
    assert r4 is not None and r4.city == "Hyderabad"
    total = d76.price_inr * 10
    assert total == 3430

    user_id = uuid.uuid4()
    conf_id = uuid.uuid4()
    now = datetime.now(UTC)

    # Missing approval for > 2000 -> 422 HIGH_VALUE_APPROVAL_REQUIRED
    with pytest.raises(AppError) as missing_exc:
        validate_high_value_approval_binding(
            None,
            user_id=user_id,
            confirmation_id=conf_id,
            cart_version=1,
            grand_total_inr=total,
            now=now,
        )
    assert missing_exc.value.code == "HIGH_VALUE_APPROVAL_REQUIRED"

    approval = HighValueApproval(
        id=uuid.uuid4(),
        approval_token_hash="a" * 64,
        user_id=user_id,
        confirmation_id=conf_id,
        cart_version=1,
        approved_total_inr=total,
        status=ConfirmationStatus.PENDING,
        expires_at=now + timedelta(minutes=5),
    )

    # Matching binding passes
    validate_high_value_approval_binding(
        approval,
        user_id=user_id,
        confirmation_id=conf_id,
        cart_version=1,
        grand_total_inr=total,
        now=now,
    )

    # Price drift invalidates approval binding
    with pytest.raises(AppError) as drift_exc:
        validate_high_value_approval_binding(
            approval,
            user_id=user_id,
            confirmation_id=conf_id,
            cart_version=1,
            grand_total_inr=total + 50,
            now=now,
        )
    assert drift_exc.value.code == "HIGH_VALUE_APPROVAL_STALE"

    # Cart mutation also invalidates persisted PENDING confirmation & approval in DB
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Hyderabad", "budget": 5000},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}
    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0076", "quantity": 10})
    assert add.status_code == 200
    cart_id = uuid.UUID(add.json()["cart_id"])
    from app.db.models import Cart

    cart_row = db_session.get(Cart, cart_id)
    assert cart_row is not None
    conf_row = OrderConfirmation(
        id=uuid.uuid4(),
        token_hash="b" * 64,
        user_id=cart_row.user_id,
        cart_id=cart_id,
        cart_version=cart_row.version,
        restaurant_id="R004",
        subtotal_inr=total,
        delivery_fee_inr=0,
        tax_inr=0,
        grand_total_inr=total,
        eta_minutes=30,
        location_source="city_centroid_fallback",
        requires_high_value_approval=True,
        status=ConfirmationStatus.PENDING,
        expires_at=now + timedelta(minutes=5),
    )
    db_session.add(conf_row)
    db_session.flush()
    hv_row = HighValueApproval(
        id=uuid.uuid4(),
        approval_token_hash="c" * 64,
        user_id=cart_row.user_id,
        confirmation_id=conf_row.id,
        cart_version=cart_row.version,
        approved_total_inr=total,
        status=ConfirmationStatus.PENDING,
        expires_at=now + timedelta(minutes=5),
    )
    db_session.add(hv_row)
    db_session.commit()

    # Mutate cart -> pending confirmation & high-value approval must become INVALIDATED
    upd = client.patch("/api/cart/items/D0076", headers=headers, json={"quantity": 11})
    assert upd.status_code == 200
    db_session.expire_all()
    assert db_session.get(OrderConfirmation, conf_row.id).status == ConfirmationStatus.INVALIDATED
    assert db_session.get(HighValueApproval, hv_row.id).status == ConfirmationStatus.INVALIDATED
