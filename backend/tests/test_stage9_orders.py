"""Stage 9 comprehensive tests: Confirmation, High-Value Approval, Placement, Cancel & Simulator."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.constants import ConfirmationStatus, OrderStatus
from app.core.errors import AppError
from app.db.models import (
    Cart,
    Dish,
    HighValueApproval,
    Order,
    OrderConfirmation,
    OrderStatusEvent,
    Restaurant,
    User,
)
from app.schemas.order import PlaceOrderRequest
from app.services.order_service import hash_secure_token, place_order, preview_order
from app.services.simulator_service import advance_due_orders


def _eval_user(
    client: TestClient,
    db_session: Session,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Hyderabad",
    budget: int = 5000,
) -> tuple[dict[str, str], User]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    uid = uuid.UUID(client.get("/api/profile", headers=headers).json()["user_id"])
    user = db_session.get(User, uid)
    assert user is not None
    return headers, user


def _add_d76(client: TestClient, headers: dict[str, str], qty: int = 1) -> dict:
    r = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0076", "quantity": qty})
    assert r.status_code == 200
    return r.json()


def test_preview_hash_storage_and_low_value_placement_idempotency(
    client: TestClient,
    db_session: Session,
) -> None:
    headers_a, user_a = _eval_user(client, db_session)
    headers_b, _ = _eval_user(client, db_session)

    # Empty cart preview -> 400 CART_EMPTY
    empty = client.post("/api/orders/preview", headers=headers_a)
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "CART_EMPTY"

    # R004 / D0076 Paneer Biryani x1 = 343 INR
    cart_resp = _add_d76(client, headers_a, qty=1)
    cart_id = uuid.UUID(cart_resp["cart_id"])

    prev = client.post("/api/orders/preview", headers=headers_a)
    assert prev.status_code == 200
    pdata = prev.json()
    raw_token = pdata["confirmation_id"]
    assert pdata["grand_total_inr"] == 343
    assert pdata["requires_high_value_approval"] is False
    assert pdata["price_changed"] is False

    # DB stores ONLY SHA-256 hash, NEVER raw token
    conf_row = db_session.query(OrderConfirmation).filter_by(user_id=user_a.id).one()
    assert conf_row.token_hash == hash_secure_token(raw_token)
    assert raw_token not in conf_row.token_hash
    assert conf_row.status == ConfirmationStatus.PENDING

    # <= 2000 rejects high-value approval issuance
    hv_reject = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": raw_token, "expected_total_inr": 343},
    )
    assert hv_reject.status_code == 409
    assert hv_reject.json()["error"]["code"] == "HIGH_VALUE_NOT_REQUIRED"

    # Missing Idempotency-Key -> 400
    no_key = client.post("/api/orders", headers=headers_a, json={"confirmation_id": raw_token})
    assert no_key.status_code == 400
    assert no_key.json()["error"]["code"] == "MISSING_IDEMPOTENCY_KEY"

    # Cross-user confirmation rejected
    cross = client.post(
        "/api/orders",
        headers={**headers_b, "Idempotency-Key": "idem-cross"},
        json={"confirmation_id": raw_token},
    )
    assert cross.status_code == 409
    assert cross.json()["error"]["code"] == "CONFIRMATION_INVALID"

    # Fabricated confirmation rejected
    fab = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "idem-fab"},
        json={"confirmation_id": "x" * 32},
    )
    assert fab.status_code == 409
    assert fab.json()["error"]["code"] == "CONFIRMATION_INVALID"

    # Valid placement -> 201 Created
    placed = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "idem-low-1"},
        json={"confirmation_id": raw_token},
    )
    assert placed.status_code == 201
    order_data = placed.json()
    order_id = order_data["order_id"]
    assert order_data["status"] == "PLACED"
    assert order_data["grand_total_inr"] == 343
    assert order_data["high_value_approved"] is False
    assert len(order_data["timeline"]) == 1
    assert order_data["timeline"][0]["to_status"] == "PLACED"

    # Cart cleared, confirmation consumed
    assert client.get("/api/cart", headers=headers_a).json()["items"] == []
    db_session.expire_all()
    assert db_session.get(OrderConfirmation, conf_row.id).status == ConfirmationStatus.CONSUMED
    assert db_session.get(Cart, cart_id).restaurant_id is None

    # Idempotent replay with SAME key -> 200 OK with same order_id
    replay = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "idem-low-1"},
        json={"confirmation_id": raw_token},
    )
    assert replay.status_code == 200
    assert replay.json()["order_id"] == order_id

    # Reusing consumed confirmation with DIFFERENT key -> 409 CONFIRMATION_ALREADY_USED
    reuse = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "idem-low-2"},
        json={"confirmation_id": raw_token},
    )
    assert reuse.status_code == 409
    assert reuse.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Order listing & cross-user isolation (404)
    listing = client.get("/api/orders", headers=headers_a)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert client.get(f"/api/orders/{order_id}", headers=headers_b).status_code == 404


def test_high_value_order_r004_d0076_x10_3430_and_all_hv_guards(
    client: TestClient,
    db_session: Session,
) -> None:
    headers_a, user_a = _eval_user(client, db_session, city="Hyderabad", budget=5000)
    headers_b, _ = _eval_user(client, db_session, city="Hyderabad", budget=5000)

    # Verified Stage 0 fixture: R004 Royal Corner 4, D0076 Paneer Biryani x10 = 3430 INR
    _add_d76(client, headers_a, qty=10)
    prev = client.post("/api/orders/preview", headers=headers_a).json()
    conf_token = prev["confirmation_id"]
    assert prev["restaurant_id"] == "R004"
    assert prev["grand_total_inr"] == 3430
    assert prev["requires_high_value_approval"] is True

    # Missing high-value approval -> 409 HIGH_VALUE_APPROVAL_REQUIRED (confirmation NOT consumed)
    missing_hv = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "hv-miss"},
        json={"confirmation_id": conf_token},
    )
    assert missing_hv.status_code == 409
    assert missing_hv.json()["error"]["code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    # Missing expected_total_inr -> 422
    no_total = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": conf_token},
    )
    assert no_total.status_code == 422

    # Mismatched expected_total_inr -> 409 HIGH_VALUE_TOTAL_MISMATCH
    bad_total = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": conf_token, "expected_total_inr": 3429},
    )
    assert bad_total.status_code == 409
    assert bad_total.json()["error"]["code"] == "HIGH_VALUE_TOTAL_MISMATCH"

    # Issue distinct HV approval token with matching expected_total_inr
    hv_resp = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": conf_token, "expected_total_inr": 3430},
    )
    assert hv_resp.status_code == 200
    hv_token = hv_resp.json()["high_value_approval_token"]
    assert hv_token != conf_token
    assert hv_resp.json()["approved_total_inr"] == 3430

    # Duplicate HV approval issuance -> 409 HIGH_VALUE_APPROVAL_ALREADY_EXISTS
    dup_hv = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": conf_token, "expected_total_inr": 3430},
    )
    assert dup_hv.status_code == 409
    assert dup_hv.json()["error"]["code"] == "HIGH_VALUE_APPROVAL_ALREADY_EXISTS"

    # Hash stored, never raw token
    hv_row = db_session.query(HighValueApproval).filter_by(user_id=user_a.id).one()
    assert hv_row.approval_token_hash == hash_secure_token(hv_token)

    # Wrong HV token -> 409 HIGH_VALUE_APPROVAL_INVALID
    bad_hv = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "hv-bad"},
        json={"confirmation_id": conf_token, "high_value_approval_token": "z" * 32},
    )
    assert bad_hv.status_code == 409
    assert bad_hv.json()["error"]["code"] == "HIGH_VALUE_APPROVAL_INVALID"

    # Cross-user attempt with stolen confirmation/hv token -> 409 CONFIRMATION_INVALID
    stolen = client.post(
        "/api/orders",
        headers={**headers_b, "Idempotency-Key": "hv-stolen"},
        json={"confirmation_id": conf_token, "high_value_approval_token": hv_token},
    )
    assert stolen.status_code == 409

    # Valid placement with both tokens -> 201 Created
    ok = client.post(
        "/api/orders",
        headers={**headers_a, "Idempotency-Key": "hv-ok"},
        json={"confirmation_id": conf_token, "high_value_approval_token": hv_token},
    )
    assert ok.status_code == 201
    assert ok.json()["grand_total_inr"] == 3430
    assert ok.json()["high_value_approved"] is True

    # Both confirmation and HV approval are CONSUMED
    db_session.expire_all()
    assert db_session.get(HighValueApproval, hv_row.id).status == ConfirmationStatus.CONSUMED


def test_expiry_price_drift_closed_restaurant_and_profile_change_at_placement(
    client: TestClient,
    db_session: Session,
) -> None:
    headers, user = _eval_user(client, db_session, diet="veg", allergens=[], city="Hyderabad")
    _add_d76(client, headers, qty=1)

    # 1. Expired confirmation -> 409 CONFIRMATION_EXPIRED
    t0 = datetime.now(UTC)
    prev1 = preview_order(db_session, user, now=t0)
    with pytest.raises(AppError) as exp_exc:
        place_order(
            db_session,
            user,
            PlaceOrderRequest(confirmation_id=prev1.confirmation_id),
            idempotency_key="exp-1",
            now=t0 + timedelta(minutes=11),
        )
    assert exp_exc.value.code == "CONFIRMATION_EXPIRED"

    # 2. Price drift after preview -> commits invalidation & returns 409 PRICE_CHANGED
    d76 = db_session.get(Dish, "D0076")
    orig_price = d76.price_inr
    prev2 = preview_order(db_session, user, now=t0)
    try:
        d76.price_inr = orig_price + 50
        db_session.commit()

        drift = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "drift-1"},
            json={"confirmation_id": prev2.confirmation_id},
        )
        assert drift.status_code == 409
        assert drift.json()["error"]["code"] == "PRICE_CHANGED"
        assert len(drift.json()["error"]["details"]["price_deltas"]) == 1

        # Fresh preview reflects price change
        prev3 = preview_order(db_session, user, now=t0)
        assert prev3.grand_total_inr == orig_price + 50
    finally:
        d76.price_inr = orig_price
        db_session.commit()

    # 3. Restaurant closes after preview -> 409 RESTAURANT_CLOSED
    prev4 = preview_order(db_session, user, now=t0)
    r4 = db_session.get(Restaurant, "R004")
    orig_open = r4.is_open
    try:
        r4.is_open = False
        db_session.commit()
        closed = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "closed-1"},
            json={"confirmation_id": prev4.confirmation_id},
        )
        assert closed.status_code == 409
        assert closed.json()["error"]["code"] == "RESTAURANT_CLOSED"
    finally:
        r4.is_open = orig_open
        db_session.commit()

    # 4. Profile allergen change after preview -> fails closed at placement (422)
    client.patch("/api/profile", headers=headers, json={"allergens": ["dairy"]})
    # D0076 has dairy or empty allergens; either way policy blocks or requires ack (never allowed silently)
    blocked = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "prof-chg"},
        json={"confirmation_id": prev4.confirmation_id},
    )
    assert blocked.status_code in (409, 422)


def test_cancellation_rules_and_simulator_lifecycle_and_recovery(
    client: TestClient,
    db_session: Session,
) -> None:
    headers_a, user_a = _eval_user(client, db_session, city="Hyderabad")
    headers_b, _ = _eval_user(client, db_session, city="Hyderabad")
    t0 = datetime.now(UTC)

    # Order 1: test cancellation from PLACED
    _add_d76(client, headers_a, qty=1)
    p1 = preview_order(db_session, user_a, now=t0)
    o1, _ = place_order(
        db_session,
        user_a,
        PlaceOrderRequest(confirmation_id=p1.confirmation_id),
        idempotency_key="sim-cancel-1",
        now=t0,
    )
    # Non-owner cancel -> 404
    assert client.post(f"/api/orders/{o1.order_id}/cancel", headers=headers_b).status_code == 404
    # Owner cancel from PLACED -> 200 CANCELLED
    c1 = client.post(f"/api/orders/{o1.order_id}/cancel", headers=headers_a, json={"reason": "Changed mind"})
    assert c1.status_code == 200
    assert c1.json()["status"] == "CANCELLED"
    assert db_session.get(Order, o1.order_id).next_transition_at is None
    # Repeated cancel -> 409 ORDER_NOT_CANCELLABLE
    assert client.post(f"/api/orders/{o1.order_id}/cancel", headers=headers_a).status_code == 409

    # Order 2: full simulator progression PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    _add_d76(client, headers_a, qty=1)
    p2 = preview_order(db_session, user_a, now=t0)
    o2, _ = place_order(
        db_session,
        user_a,
        PlaceOrderRequest(confirmation_id=p2.confirmation_id),
        idempotency_key="sim-full-2",
        now=t0,
    )

    # Before due time -> nothing advances
    assert advance_due_orders(db_session, now=t0 + timedelta(seconds=5)) == []

    # Step 1: PLACED -> ACCEPTED (+20s)
    t1 = t0 + timedelta(seconds=21)
    tr1 = advance_due_orders(db_session, now=t1)
    assert any(t["order_id"] == str(o2.order_id) and t["to_status"] == "ACCEPTED" for t in tr1)

    # Cancelled order 1 was NOT advanced
    assert db_session.get(Order, o1.order_id).status == OrderStatus.CANCELLED

    # Step 2: ACCEPTED -> PREPARING (+30s)
    t2 = t1 + timedelta(seconds=31)
    tr2 = advance_due_orders(db_session, now=t2)
    assert any(t["order_id"] == str(o2.order_id) and t["to_status"] == "PREPARING" for t in tr2)

    # Cancel from PREPARING -> 409 ORDER_NOT_CANCELLABLE
    assert client.post(f"/api/orders/{o2.order_id}/cancel", headers=headers_a).status_code == 409

    # Step 3: PREPARING -> OUT_FOR_DELIVERY (+30s)
    t3 = t2 + timedelta(seconds=31)
    tr3 = advance_due_orders(db_session, now=t3)
    assert any(t["order_id"] == str(o2.order_id) and t["to_status"] == "OUT_FOR_DELIVERY" for t in tr3)

    # Step 4: OUT_FOR_DELIVERY -> DELIVERED (+30s)
    t4 = t3 + timedelta(seconds=31)
    tr4 = advance_due_orders(db_session, now=t4)
    assert any(t["order_id"] == str(o2.order_id) and t["to_status"] == "DELIVERED" for t in tr4)
    assert db_session.get(Order, o2.order_id).next_transition_at is None

    # No duplicate status events & delivered order never advances again
    assert advance_due_orders(db_session, now=t4 + timedelta(minutes=10)) == []
    events = (
        db_session.query(OrderStatusEvent)
        .filter_by(order_id=o2.order_id)
        .order_by(OrderStatusEvent.id.asc())
        .all()
    )
    assert [e.to_status for e in events] == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.PREPARING,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
    ]

    # Concurrent FOR UPDATE SKIP LOCKED check using two independent DB sessions
    _add_d76(client, headers_a, qty=1)
    p3 = preview_order(db_session, user_a, now=t0)
    o3, _ = place_order(
        db_session,
        user_a,
        PlaceOrderRequest(confirmation_id=p3.confirmation_id),
        idempotency_key="sim-skip-3",
        now=t0,
    )
    session_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    s1 = session_factory()
    s2 = session_factory()
    try:
        # s1 locks o3 FOR UPDATE; s2 calling advance_due_orders must skip it cleanly
        locked = s1.query(Order).filter_by(id=o3.order_id).with_for_update().one()
        assert locked.status == OrderStatus.PLACED
        skipped = advance_due_orders(s2, now=t0 + timedelta(seconds=25))
        assert all(t["order_id"] != str(o3.order_id) for t in skipped)
        s1.rollback()
        # Crash recovery: once lock releases, overdue order advances on next tick
        recovered = advance_due_orders(s2, now=t0 + timedelta(minutes=5))
        assert any(t["order_id"] == str(o3.order_id) and t["to_status"] == "ACCEPTED" for t in recovered)
    finally:
        s1.close()
        s2.close()


def test_remediation_gaps_boundary_snapshot_budget_clear_sse_rollback_and_concurrency(
    client: TestClient,
    db_session: Session,
) -> None:
    import concurrent.futures
    from unittest.mock import patch

    from sqlalchemy.exc import IntegrityError

    from app.services.order_service import cancel_order

    headers, user = _eval_user(client, db_session, diet="veg", allergens=[], city="Hyderabad", budget=5000)

    # 1. Delivery address snapshot persists & stays immutable after address deletion
    addr = client.post(
        "/api/addresses",
        headers=headers,
        json={
            "label": "Office",
            "street_line": "42 Jubilee Hills",
            "city": "Hyderabad",
            "lat": 17.43,
            "lng": 78.40,
            "set_default": True,
        },
    )
    assert addr.status_code == 201
    addr_id = addr.json()["id"]
    _add_d76(client, headers, qty=1)
    p_snap = client.post("/api/orders/preview", headers=headers).json()
    o_snap = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": "snap-1"},
        json={"confirmation_id": p_snap["confirmation_id"]},
    )
    assert o_snap.status_code == 201
    snap_order_id = uuid.UUID(o_snap.json()["order_id"])
    assert db_session.get(Order, snap_order_id).delivery_address_snapshot == "Office: 42 Jubilee Hills, Hyderabad"
    client.patch("/api/profile", headers=headers, json={"default_address_id": None})
    assert client.delete(f"/api/addresses/{addr_id}", headers=headers).status_code == 204
    db_session.expire_all()
    assert db_session.get(Order, snap_order_id).delivery_address_snapshot == "Office: 42 Jubilee Hills, Hyderabad"

    # 2. SSE stream emits terminal order.status_changed for CANCELLED order & closes cleanly
    assert client.post(f"/api/orders/{snap_order_id}/cancel", headers=headers).status_code == 200
    with client.stream("GET", f"/api/orders/{snap_order_id}/stream", headers=headers) as stream:
        assert stream.status_code == 200
        body = "".join(stream.iter_text())
        assert "event: order.status_changed" in body
        assert '"status":"CANCELLED"' in body

    # 3. API-level 2000 vs 2001 high-value boundary + price_changed on preview
    d76 = db_session.get(Dish, "D0076")
    orig_price = d76.price_inr
    try:
        _add_d76(client, headers, qty=1)
        d76.price_inr = 2000
        db_session.commit()
        p2000 = client.post("/api/orders/preview", headers=headers).json()
        assert p2000["price_changed"] is True
        assert p2000["grand_total_inr"] == 2000
        assert p2000["requires_high_value_approval"] is False

        d76.price_inr = 2001
        db_session.commit()
        p2001 = client.post("/api/orders/preview", headers=headers).json()
        assert p2001["grand_total_inr"] == 2001
        assert p2001["requires_high_value_approval"] is True

        # explicit_max_budget_inr blocks preview and placement
        bad_prev = client.post("/api/orders/preview", headers=headers, json={"explicit_max_budget_inr": 2000})
        assert bad_prev.status_code == 422
        assert bad_prev.json()["error"]["code"] == "BUDGET_EXCEEDED"
        bad_place = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "b-exc"},
            json={"confirmation_id": p2001["confirmation_id"], "explicit_max_budget_inr": 2000},
        )
        assert bad_place.status_code == 422
        assert bad_place.json()["error"]["code"] == "BUDGET_EXCEEDED"

        # 4. Cart cleared after preview -> 409 CONFIRMATION_STALE
        assert client.delete("/api/cart", headers=headers).status_code == 200
        stale = client.post(
            "/api/orders",
            headers={**headers, "Idempotency-Key": "cleared-1"},
            json={"confirmation_id": p2001["confirmation_id"]},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "CONFIRMATION_STALE"

        # 5. HV approval revalidation rejects closed restaurant after preview
        _add_d76(client, headers, qty=1)
        p_hv = client.post("/api/orders/preview", headers=headers).json()
        r4 = db_session.get(Restaurant, "R004")
        orig_open = r4.is_open
        try:
            r4.is_open = False
            db_session.commit()
            hv_closed = client.post(
                "/api/orders/high-value-approval",
                headers=headers,
                json={"confirmation_id": p_hv["confirmation_id"], "expected_total_inr": 2001},
            )
            assert hv_closed.status_code == 409
            assert hv_closed.json()["error"]["code"] == "RESTAURANT_CLOSED"
        finally:
            r4.is_open = orig_open
            db_session.commit()

        # Restore normal price (343) to test non-idempotency IntegrityError without HV token
        d76.price_inr = orig_price
        db_session.commit()
        p_norm = client.post("/api/orders/preview", headers=headers).json()

        class _FakeDiag:
            constraint_name = "ck_orders_grand_total_positive"

        class _FakeOrig(Exception):
            diag = _FakeDiag()

        with patch("app.services.order_service.OrderItem", side_effect=IntegrityError("stmt", {}, _FakeOrig())):
            with pytest.raises(IntegrityError):
                place_order(
                    db_session,
                    user,
                    PlaceOrderRequest(confirmation_id=p_norm["confirmation_id"]),
                    idempotency_key="non-idem-err",
                )
        # Confirmation must remain PENDING after rolled-back failure
        conf_check = (
            db_session.query(OrderConfirmation)
            .filter_by(token_hash=hash_secure_token(p_norm["confirmation_id"]))
            .one()
        )
        assert conf_check.status == ConfirmationStatus.PENDING
    finally:
        d76.price_inr = orig_price
        db_session.commit()

    # 6. True concurrent simultaneous place_order across TWO independent DB sessions
    user_id = user.id
    _add_d76(client, headers, qty=1)
    p_race = client.post("/api/orders/preview", headers=headers).json()
    session_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)

    def _attempt_place(idem_key: str) -> str:
        with session_factory() as s:
            u = s.get(User, user_id)
            try:
                place_order(
                    s,
                    u,
                    PlaceOrderRequest(confirmation_id=p_race["confirmation_id"]),
                    idempotency_key=idem_key,
                )
                return "CREATED"
            except AppError as exc:
                return exc.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt_place, "race-key-1")
        f2 = pool.submit(_attempt_place, "race-key-2")
        outcomes = sorted([f1.result(), f2.result()])
    assert outcomes == ["CONFIRMATION_ALREADY_USED", "CREATED"]

    # 7. Concurrent cancel vs simulator race across TWO independent DB sessions
    race_order = db_session.query(Order).filter_by(user_id=user_id, idempotency_key="race-key-1").one_or_none()
    if race_order is None:
        race_order = db_session.query(Order).filter_by(user_id=user_id, idempotency_key="race-key-2").one()
    race_order_id = race_order.id
    due_time = datetime.now(UTC) + timedelta(minutes=5)

    def _race_cancel() -> str:
        with session_factory() as s:
            u = s.get(User, user_id)
            try:
                cancel_order(s, u, race_order_id, reason="Race cancel", now=due_time)
                return "CANCELLED"
            except AppError as exc:
                return exc.code

    def _race_sim() -> int:
        with session_factory() as s:
            return len(advance_due_orders(s, now=due_time))

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fc = pool.submit(_race_cancel)
        fs = pool.submit(_race_sim)
        fc.result()
        fs.result()
    db_session.expire_all()
    final_order = db_session.get(Order, race_order.id)
    assert final_order.status in (OrderStatus.CANCELLED, OrderStatus.ACCEPTED)
