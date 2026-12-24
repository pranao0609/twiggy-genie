"""Stage 16 tests: Live Order Tracking SSE, Replay, Broker, Security & Genie (G3)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.constants import OrderStatus
from app.db.models import Order
from app.services.order_events import (
    OrderEventBroker,
    build_event_payload,
    load_order_events_after,
    parse_last_event_id,
)
from app.services.simulator_service import advance_due_orders


def _eval_user(client: TestClient, *, city: str = "Hyderabad", diet: str = "veg", budget: int = 5000) -> dict[str, str]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _place_order(client: TestClient, headers: dict[str, str], *, dish_id: str = "D1879") -> str:
    r_add = client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": 1})
    assert r_add.status_code == 200, r_add.text
    r_prev = client.post("/api/orders/preview", headers=headers, json={})
    assert r_prev.status_code == 200, r_prev.text
    r_ord = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": f"s16-{uuid.uuid4().hex[:12]}"},
        json={"confirmation_id": r_prev.json()["confirmation_id"]},
    )
    assert r_ord.status_code == 201, r_ord.text
    return r_ord.json()["order_id"]


def _parse_order_sse(raw: str) -> list[tuple[str | None, str | None, dict]]:
    out: list[tuple[str | None, str | None, dict]] = []
    for block in raw.split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln and not ln.startswith(":")]
        if not lines:
            continue
        eid: str | None = None
        etype: str | None = None
        data_lines: list[str] = []
        for ln in lines:
            if ln.startswith("id:"):
                eid = ln[3:].strip()
            elif ln.startswith("event:"):
                etype = ln[6:].strip()
            elif ln.startswith("data:"):
                data_lines.append(ln[5:].lstrip())
        if data_lines:
            out.append((eid, etype, json.loads("\n".join(data_lines))))
    return out


def test_stage16_last_event_id_validation_and_broker_isolation() -> None:
    assert parse_last_event_id(None) is None
    assert parse_last_event_id("") is None
    assert parse_last_event_id("42") == 42

    for bad in ("abc", "-1", "1.5", "1; DROP TABLE orders", "999999999999999999999999"):
        try:
            parse_last_event_id(bad)
            raise AssertionError(f"Expected ValueError for {bad!r}")
        except ValueError:
            pass

    broker = OrderEventBroker(max_queue_size=4)
    oid = uuid.uuid4()
    q1 = broker.subscribe(oid)
    q2 = broker.subscribe(oid)
    assert broker.subscriber_count(oid) == 2

    # Disconnecting one subscriber does not affect the other
    broker.unsubscribe(oid, q1)
    assert broker.subscriber_count(oid) == 1
    broker.unsubscribe(oid, q2)
    assert broker.subscriber_count(oid) == 0


def test_stage16_sse_replay_headers_ownership_and_terminal_close(
    client: TestClient,
    db_session: Session,
) -> None:
    headers_a = _eval_user(client)
    headers_b = _eval_user(client)
    oid = _place_order(client, headers_a)

    # Advance order through full lifecycle to terminal DELIVERED
    now = datetime.now(UTC) + timedelta(minutes=10)
    for _ in range(4):
        advance_due_orders(db_session, now=now)
        now = now + timedelta(minutes=30)

    # Security: User A valid, missing auth -> 401, User B -> 404, malformed Last-Event-ID -> 400
    assert client.get(f"/api/orders/{oid}/stream").status_code == 401
    assert (
        client.get(f"/api/orders/{oid}/stream", headers={"Authorization": "Bearer invalid"}).status_code
        == 401
    )
    assert client.get(f"/api/orders/{oid}/stream", headers=headers_b).status_code == 404
    assert (
        client.get(f"/api/orders/{oid}/stream", headers={**headers_a, "Last-Event-ID": "bad"}).status_code
        == 400
    )

    # Full replay in strict chronological order, closes cleanly after DELIVERED
    with client.stream("GET", f"/api/orders/{oid}/stream", headers=headers_a) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        assert "no-cache" in resp.headers["cache-control"]
        assert resp.headers.get("x-accel-buffering") == "no"
        raw = resp.read().decode("utf-8")

    # Zero secrets leaked in SSE stream
    assert "Bearer" not in raw
    assert "idempotency" not in raw.lower()
    assert "confirmation_id" not in raw.lower()
    assert "high_value_approval_token" not in raw.lower()

    events = _parse_order_sse(raw)
    statuses = [payload["status"] for _, et, payload in events if et == "order.status_changed"]
    assert statuses == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    ids = [int(eid) for eid, _, _ in events if eid is not None]
    assert ids == sorted(ids) and len(ids) == len(set(ids))

    # Reconnect with Last-Event-ID set to the 2nd event (ACCEPTED) -> replays ONLY missed 3 events!
    with client.stream(
        "GET",
        f"/api/orders/{oid}/stream",
        headers={**headers_a, "Last-Event-ID": str(ids[1])},
    ) as resp_replay:
        assert resp_replay.status_code == 200
        replayed = _parse_order_sse(resp_replay.read().decode("utf-8"))

    replayed_statuses = [p["status"] for _, _, p in replayed]
    assert replayed_statuses == ["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

    # Reconnect with Last-Event-ID at latest event -> zero duplicate events emitted
    with client.stream(
        "GET",
        f"/api/orders/{oid}/stream",
        headers={**headers_a, "Last-Event-ID": str(ids[-1])},
    ) as resp_none:
        assert resp_none.status_code == 200
        assert _parse_order_sse(resp_none.read().decode("utf-8")) == []

    # Payload helper builds safe_order_reference
    rows = load_order_events_after(db_session, uuid.UUID(oid))
    sample = build_event_payload(rows[-1])
    assert sample.safe_order_reference.startswith("TG-")
    assert sample.is_terminal is True


def test_stage16_cancelled_order_stops_and_genie_multi_order_tracking(
    client: TestClient,
    db_session: Session,
) -> None:
    headers = _eval_user(client)
    oid1 = _place_order(client, headers)
    oid2 = _place_order(client, headers)

    # Genie with multiple active orders asks which one instead of guessing
    r_ask = client.post("/api/agent/chat", headers=headers, json={"message": "Where is my order?"})
    assert r_ask.status_code == 200
    assert "multiple active orders" in r_ask.json()["assistant_reply"].lower()
    assert oid1 in r_ask.json()["assistant_reply"]
    assert oid2 in r_ask.json()["assistant_reply"]

    # Cancel order 1 -> simulator MUST NOT advance it further
    r_cancel = client.post(f"/api/orders/{oid1}/cancel", headers=headers, json={"reason": "Test cancel"})
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
    advance_due_orders(db_session, now=datetime.now(UTC) + timedelta(hours=2))
    assert db_session.get(Order, uuid.UUID(oid1)).status == OrderStatus.CANCELLED  # type: ignore[union-attr]

    # Now only 1 active order (oid2) remains -> Genie resolves and tracks it automatically!
    r_single = client.post("/api/agent/chat", headers=headers, json={"message": "Where is my order?"})
    assert r_single.status_code == 200
    assert r_single.json()["workflow_status"] == "tracking"
    assert oid2 in r_single.json()["assistant_reply"]
