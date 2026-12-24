"""Multi-worker safe, DB-driven order lifecycle simulator (Stage 9).

Allowed automated transitions:
    PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED

DELIVERED and CANCELLED are terminal (next_transition_at = NULL).
Uses PostgreSQL FOR UPDATE SKIP LOCKED and UNIQUE (order_id, to_status)
so concurrent workers and crash/restart replays never duplicate transitions.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import OrderStatus
from app.db.models import Order, OrderStatusEvent
from app.services.order_events import publish_order_events_after_commit

NEXT_SIMULATOR_TRANSITION: dict[OrderStatus, OrderStatus] = {
    OrderStatus.PLACED: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED: OrderStatus.PREPARING,
    OrderStatus.PREPARING: OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
}


def stage_delay_seconds(from_status: OrderStatus, to_status: OrderStatus) -> int:
    """Return configured duration (in seconds) for an order lifecycle stage."""
    settings = get_settings()
    if from_status == OrderStatus.PLACED and to_status == OrderStatus.ACCEPTED:
        return settings.simulator_placed_to_accepted_seconds
    if from_status == OrderStatus.ACCEPTED and to_status == OrderStatus.PREPARING:
        return settings.simulator_accepted_to_preparing_seconds
    if from_status == OrderStatus.PREPARING and to_status == OrderStatus.OUT_FOR_DELIVERY:
        return settings.simulator_preparing_to_out_for_delivery_seconds
    if from_status == OrderStatus.OUT_FOR_DELIVERY and to_status == OrderStatus.DELIVERED:
        return settings.simulator_out_for_delivery_to_delivered_seconds
    raise ValueError(f"Unsupported simulator transition: {from_status.value} -> {to_status.value}")


def next_due_timestamp(current_status: OrderStatus, base_time: datetime) -> datetime | None:
    """Compute the next_transition_at timestamp for a newly entered status."""
    next_status = NEXT_SIMULATOR_TRANSITION.get(current_status)
    if next_status is None:
        return None
    return base_time + timedelta(seconds=stage_delay_seconds(current_status, next_status))


def advance_due_orders(
    db: Session,
    *,
    now: datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, str]]:
    """Advance due orders by exactly ONE valid state transition atomically.

    Safe across multiple concurrent workers via FOR UPDATE SKIP LOCKED.
    Tests should pass an explicit timezone-aware `now` instead of sleeping.
    """
    settings = get_settings()
    eval_now = now if now is not None else datetime.now(UTC)
    if eval_now.tzinfo is None or eval_now.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")
    batch_limit = limit if limit is not None else settings.simulator_batch_limit

    due_orders = db.scalars(
        select(Order)
        .where(
            Order.next_transition_at.is_not(None),
            Order.next_transition_at <= eval_now,
            Order.status.notin_((OrderStatus.DELIVERED, OrderStatus.CANCELLED)),
        )
        .order_by(Order.next_transition_at.asc(), Order.id.asc())
        .with_for_update(skip_locked=True)
        .limit(batch_limit)
    ).all()

    transitions: list[dict[str, str]] = []
    inserted_events: list[OrderStatusEvent] = []
    for order in due_orders:
        from_status = order.status
        to_status = NEXT_SIMULATOR_TRANSITION.get(from_status)
        if to_status is None:
            order.next_transition_at = None
            continue

        order.status = to_status
        order.next_transition_at = next_due_timestamp(to_status, eval_now)
        order.updated_at = eval_now

        event_stmt = (
            pg_insert(OrderStatusEvent)
            .values(
                order_id=order.id,
                from_status=from_status,
                to_status=to_status,
                actor="simulator",
                note=f"Simulated transition {from_status.value} -> {to_status.value}",
                created_at=eval_now,
            )
            .on_conflict_do_nothing(index_elements=["order_id", "to_status"])
            .returning(OrderStatusEvent)
        )
        inserted_ev = db.scalars(event_stmt).first()
        if inserted_ev is not None:
            inserted_events.append(inserted_ev)
        transitions.append(
            {
                "order_id": str(order.id),
                "from_status": from_status.value,
                "to_status": to_status.value,
            }
        )

    db.commit()
    # Publish strictly AFTER commit so rolled-back/failed transitions never emit events.
    if inserted_events:
        publish_order_events_after_commit(inserted_events)
    return transitions
