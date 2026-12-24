"""Centralized post-commit order lifecycle event hub & PostgreSQL replay helpers (Stage 16 — G3).

Design:
- PostgreSQL `order_status_events` is the single durable source of truth (no duplicate table).
- `OrderStatusEvent.id` (monotonic BIGSERIAL) serves as the stable SSE `id` and `Last-Event-ID` cursor.
- In-process `OrderEventBroker` provides immediate fan-out across concurrent subscribers on the
  same worker, while PostgreSQL replay guarantees multi-worker delivery and restart recovery.
- Events are published strictly AFTER database transactions successfully commit.
"""

from __future__ import annotations

import queue
import threading
import uuid
from collections import defaultdict
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import OrderStatus
from app.db.models import OrderStatusEvent

MAX_EVENT_ID = 9_223_372_036_854_775_807  # PostgreSQL BIGINT max

_STATUS_MESSAGES: dict[OrderStatus, str] = {
    OrderStatus.PLACED: "Your order has been placed.",
    OrderStatus.ACCEPTED: "The restaurant has accepted your order.",
    OrderStatus.PREPARING: "Your food is being prepared.",
    OrderStatus.OUT_FOR_DELIVERY: "Your order has been picked up by the delivery partner and is now out for delivery.",
    OrderStatus.DELIVERED: "Your order has been delivered. Enjoy your meal!",
    OrderStatus.CANCELLED: "Your order has been cancelled.",
}


def safe_order_reference(order_id: uuid.UUID | str) -> str:
    return f"TG-{str(order_id)[:8].upper()}"


class OrderLifecycleEventPayload(BaseModel):
    """Strict, secret-free SSE payload for `order.status_changed`."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    order_id: str
    safe_order_reference: str
    status: str
    previous_status: str | None = None
    event_timestamp: datetime
    actor: str
    note: str | None = None
    message: str
    is_terminal: bool


def build_event_payload(ev: OrderStatusEvent) -> OrderLifecycleEventPayload:
    return OrderLifecycleEventPayload(
        event_id=str(ev.id),
        order_id=str(ev.order_id),
        safe_order_reference=safe_order_reference(ev.order_id),
        status=ev.to_status.value,
        previous_status=ev.from_status.value if ev.from_status is not None else None,
        event_timestamp=ev.created_at,
        actor=ev.actor,
        note=ev.note,
        message=_STATUS_MESSAGES.get(ev.to_status, f"Order status updated to {ev.to_status.value}."),
        is_terminal=ev.to_status in (OrderStatus.DELIVERED, OrderStatus.CANCELLED),
    )


def format_order_sse(payload: OrderLifecycleEventPayload) -> str:
    return f"id: {payload.event_id}\nevent: order.status_changed\ndata: {payload.model_dump_json()}\n\n"


def format_order_keepalive() -> str:
    return ": keepalive\n\n"


def parse_last_event_id(raw: str | None) -> int | None:
    """Strictly validate SSE `Last-Event-ID` header value.

    Returns None when absent/blank; raises ValueError for malformed or negative values.
    """
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if not cleaned.isdigit():
        raise ValueError("Invalid Last-Event-ID: must be a non-negative integer.")
    val = int(cleaned)
    if val < 0 or val > MAX_EVENT_ID:
        raise ValueError("Invalid Last-Event-ID: out of range.")
    return val


def load_order_events_after(
    db: Session,
    order_id: uuid.UUID,
    *,
    after_event_id: int | None = None,
) -> list[OrderStatusEvent]:
    """Load persisted lifecycle events for a single order in strict chronological order."""
    stmt = (
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order_id)
        .order_by(OrderStatusEvent.id.asc())
    )
    if after_event_id is not None:
        stmt = stmt.where(OrderStatusEvent.id > after_event_id)
    return list(db.scalars(stmt).all())


class OrderEventBroker:
    """Thread-safe bounded in-process fan-out broker (supplemented by PostgreSQL replay)."""

    def __init__(self, max_queue_size: int = 64) -> None:
        self._lock = threading.Lock()
        self._max_queue_size = max_queue_size
        self._subscribers: dict[str, set[queue.Queue[OrderLifecycleEventPayload]]] = defaultdict(set)

    def subscribe(self, order_id: uuid.UUID | str) -> queue.Queue[OrderLifecycleEventPayload]:
        q: queue.Queue[OrderLifecycleEventPayload] = queue.Queue(maxsize=self._max_queue_size)
        key = str(order_id)
        with self._lock:
            self._subscribers[key].add(q)
        return q

    def unsubscribe(
        self,
        order_id: uuid.UUID | str,
        q: queue.Queue[OrderLifecycleEventPayload],
    ) -> None:
        key = str(order_id)
        with self._lock:
            subs = self._subscribers.get(key)
            if subs is not None:
                subs.discard(q)
                if not subs:
                    del self._subscribers[key]

    def subscriber_count(self, order_id: uuid.UUID | str) -> int:
        with self._lock:
            return len(self._subscribers.get(str(order_id), ()))

    def publish(self, payload: OrderLifecycleEventPayload) -> None:
        key = payload.order_id
        with self._lock:
            subs = list(self._subscribers.get(key, ()))
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                # Drop oldest event so slow consumers never block lifecycle commits.
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except queue.Empty:
                    pass


order_event_broker = OrderEventBroker()


def publish_order_events_after_commit(events: list[OrderStatusEvent]) -> None:
    """Publish committed OrderStatusEvent rows to active in-process subscribers."""
    for ev in events:
        order_event_broker.publish(build_event_payload(ev))
