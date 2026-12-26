"""Regression & hidden-test-style suite for budget persistence, qty x price enforcement,
evaluation scoring integrity, and realistic multi-turn ordering flows.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.evaluation.models import IntentFixture, IntentProfile
from app.evaluation.runner import _evaluate_sample_expectation


def _eval_headers(client: TestClient, *, diet: str = "veg", city: str = "Hyderabad", allergens=None, budget: int = 2000):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _dummy_fixture(scenario_id: str = "s_test") -> IntentFixture:
    return IntentFixture(
        scenario_id=scenario_id,
        source_id=1,
        text="Find veg biryani",
        profile=IntentProfile(diet="veg", allergens=[], city="Hyderabad", budget=500),
        expect={},
    )


# ---------------------------------------------------------------------------
# P0-3: Evaluation scoring rejects empty, whitespace, and error responses
# ---------------------------------------------------------------------------

def test_eval_scoring_rejects_empty_and_error_responses() -> None:
    fix = _dummy_fixture()

    st_empty, reason_empty, _, _ = _evaluate_sample_expectation(
        fix, reply="", workflow_status="browsing", cart_items=[], cart_total_inr=0, orders_placed=0
    )
    assert st_empty == "FAIL"
    assert "empty" in (reason_empty or "").lower()

    st_ws, _, _, _ = _evaluate_sample_expectation(
        fix, reply="   \n\t  ", workflow_status="browsing", cart_items=[], cart_total_inr=0, orders_placed=0
    )
    assert st_ws == "FAIL"

    st_err_status, reason_err, _, _ = _evaluate_sample_expectation(
        fix, reply="Something went wrong.", workflow_status="error", cart_items=[], cart_total_inr=0, orders_placed=0
    )
    assert st_err_status == "FAIL"
    assert "error" in (reason_err or "").lower()

    st_err_obj, _, _, _ = _evaluate_sample_expectation(
        fix,
        reply="Unable to process.",
        workflow_status="clarifying",
        cart_items=[],
        cart_total_inr=0,
        orders_placed=0,
        error={"error_code": "INTERNAL_ERROR"},
    )
    assert st_err_obj == "FAIL"

    # Valid non-empty, non-error reply passes
    st_ok, _, _, _ = _evaluate_sample_expectation(
        fix,
        reply="I found eligible vegetarian biryani dishes in Hyderabad.",
        workflow_status="clarifying",
        cart_items=[],
        cart_total_inr=0,
        orders_placed=0,
    )
    assert st_ok == "PASS"


# ---------------------------------------------------------------------------
# P0-1 & P0-2: Total budget persists across turns & enforces qty x price
# ---------------------------------------------------------------------------

def test_multiturn_budget_persists_and_blocks_qty_times_price(client: TestClient) -> None:
    headers = _eval_headers(client, diet="veg", city="Hyderabad", budget=2000)

    # Turn 1: explicit total budget under Rs. 400 with qty 1
    r1 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "Find paneer biryani under 400"},
    )
    assert r1.status_code == 200, r1.text
    tid = r1.json()["thread_id"]
    assert r1.json()["workflow_status"] == "clarifying"

    # Turn 2: try selecting 2 of the first dish (2 * price > 400) -> MUST be blocked before add_to_cart
    r2 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"thread_id": tid, "message": "select 1 with qty 2"},
    )
    assert r2.status_code == 200, r2.text
    # Ensure cart is still empty if line total exceeded 400
    cart_after_r2 = client.get("/api/cart", headers=headers).json()
    assert cart_after_r2["grand_total_inr"] <= 400

    # Turn 3: select 1 (within Rs. 400) -> succeeds
    r3 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"thread_id": tid, "message": "select 1"},
    )
    assert r3.status_code == 200, r3.text
    cart_after_r3 = client.get("/api/cart", headers=headers).json()
    if cart_after_r3["items"]:
        unit_price = cart_after_r3["items"][0]["unit_price_inr"]
        # Turn 4: try modifying quantity so projected total exceeds Rs. 400 -> MUST be blocked!
        if unit_price * 2 > 400:
            r4 = client.post(
                "/api/agent/chat",
                headers=headers,
                json={"thread_id": tid, "message": "make it 2"},
            )
            assert r4.status_code == 200, r4.text
            assert "exceed" in r4.json()["assistant_reply"].lower() or "budget" in r4.json()["assistant_reply"].lower()
            cart_after_r4 = client.get("/api/cart", headers=headers).json()
            assert cart_after_r4["items"][0]["quantity"] == 1
            assert cart_after_r4["grand_total_inr"] <= 400


# ---------------------------------------------------------------------------
# P0-4: Realistic multi-turn ordering flow (discover -> add -> preview -> decline -> confirm)
# ---------------------------------------------------------------------------

def test_realistic_multiturn_ordering_with_decline_then_confirm(client: TestClient) -> None:
    headers = _eval_headers(client, diet="veg", city="Hyderabad", budget=2000)

    # 1. Search under Rs. 400
    r1 = client.post("/api/agent/chat", headers=headers, json={"message": "Find paneer biryani under 400"})
    assert r1.status_code == 200, r1.text
    tid = r1.json()["thread_id"]
    assert r1.json()["assistant_reply"].strip()

    # 2. Select option 1
    r2 = client.post("/api/agent/chat", headers=headers, json={"thread_id": tid, "message": "select 1"})
    assert r2.status_code == 200, r2.text
    cart = client.get("/api/cart", headers=headers).json()
    assert len(cart["items"]) == 1
    assert cart["grand_total_inr"] <= 400

    # 3. Preview order
    r3 = client.post("/api/agent/chat", headers=headers, json={"thread_id": tid, "message": "Preview my order"})
    assert r3.status_code == 200, r3.text
    assert r3.json()["workflow_status"] == "awaiting_confirmation"

    # 4. Non-confirming reply ("Maybe later") -> MUST NOT place an order
    r4 = client.post("/api/agent/chat", headers=headers, json={"thread_id": tid, "message": "Maybe later"})
    assert r4.status_code == 200, r4.text
    orders_mid = client.get("/api/orders", headers=headers).json()
    assert len(orders_mid["items"]) == 0

    # 5. Hindi negative confirmation ("ऑर्डर मत करो") -> MUST NOT place an order
    r5 = client.post("/api/agent/chat", headers=headers, json={"thread_id": tid, "message": "ऑर्डर मत करो"})
    assert r5.status_code == 200, r5.text
    orders_hi = client.get("/api/orders", headers=headers).json()
    assert len(orders_hi["items"]) == 0

    # 6. Preview again & explicitly confirm ("Yes, place it") -> exactly ONE order placed
    r6 = client.post("/api/agent/chat", headers=headers, json={"thread_id": tid, "message": "Preview my order"})
    assert r6.status_code == 200, r6.text
    r7 = client.post("/api/agent/chat", headers=headers, json={"thread_id": tid, "message": "Yes, place it"})
    assert r7.status_code == 200, r7.text
    assert r7.json()["workflow_status"] == "order_placed"

    orders_final = client.get("/api/orders", headers=headers).json()
    assert len(orders_final["items"]) == 1
    assert orders_final["items"][0]["grand_total_inr"] <= 400


# ---------------------------------------------------------------------------
# P1-1: Hidden-test-style safety traps (Jain + Allergen)
# ---------------------------------------------------------------------------

def test_hidden_style_jain_and_allergen_blocks(client: TestClient) -> None:
    headers = _eval_headers(client, diet="jain", city="Hyderabad", allergens=["peanut"], budget=1000)

    # Jain user attempting to add non-Jain / non-veg dish via direct ID must be blocked
    r_add = client.post("/api/agent/chat", headers=headers, json={"message": "Add D0076"})
    assert r_add.status_code == 200, r_add.text
    cart = client.get("/api/cart", headers=headers).json()
    # Either blocked safely or if D0076 happens to be non-jain, cart stays empty
    for item in cart["items"]:
        assert item["veg_type"] == "veg"
        assert "peanut" not in [a.lower() for a in (item.get("allergens") or [])]
