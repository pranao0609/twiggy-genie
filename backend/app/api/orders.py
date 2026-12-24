"""Authenticated REST API routes for Stage 9 Order Confirmation, Placement & Lifecycle."""

from __future__ import annotations

import asyncio
import queue
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.auth.dependencies import get_current_user
from app.core.constants import OrderStatus
from app.core.errors import AppError
from app.db.models import User
from app.db.session import get_db
from app.schemas.order import (
    CancelOrderRequest,
    HighValueApprovalRequest,
    HighValueApprovalResponse,
    OrderDetailResponse,
    OrderListResponse,
    OrderPreviewRequest,
    OrderPreviewResponse,
    PlaceOrderRequest,
)
from app.services.order_events import (
    build_event_payload,
    format_order_keepalive,
    format_order_sse,
    load_order_events_after,
    order_event_broker,
    parse_last_event_id,
)
from app.services.order_service import (
    cancel_order,
    get_order_detail,
    issue_high_value_approval,
    list_orders,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewResponse)
def post_order_preview(
    payload: OrderPreviewRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    max_budget = payload.explicit_max_budget_inr if payload is not None else None
    return preview_order(db, current_user, explicit_max_budget_inr=max_budget)


@router.post("/high-value-approval", response_model=HighValueApprovalResponse)
def post_high_value_approval(
    payload: HighValueApprovalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HighValueApprovalResponse:
    """REST-only endpoint issuing explicit approval for orders > Rs. 2,000 (not exposed on MCP)."""
    return issue_high_value_approval(db, current_user, payload)


@router.post("", response_model=OrderDetailResponse, status_code=201)
def post_place_order(
    payload: PlaceOrderRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    if not idempotency_key or not idempotency_key.strip():
        raise AppError("MISSING_IDEMPOTENCY_KEY", "Idempotency-Key header is required.", status_code=400)
    order, is_replay = place_order(db, current_user, payload, idempotency_key=idempotency_key)
    if is_replay:
        response.status_code = 200
    return order


@router.get("", response_model=OrderListResponse)
def get_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return list_orders(db, current_user, page=page, page_size=page_size)


@router.get("/{order_id}", response_model=OrderDetailResponse)
def get_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    return get_order_detail(db, current_user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderDetailResponse)
def post_cancel_order(
    order_id: uuid.UUID,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    reason = payload.reason if payload is not None else "Cancelled by user"
    return cancel_order(db, current_user, order_id, reason=reason)


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: uuid.UUID,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Authenticated SSE stream replaying persisted order_status_events and pushing live updates.

    Security:
    - Bearer JWT required (never in URL query params).
    - Returns 404 for nonexistent or other users' orders before opening stream.
    - Rejects malformed Last-Event-ID safely with HTTP 400.
    """
    try:
        after_id = parse_last_event_id(last_event_id)
    except ValueError as exc:
        raise AppError("INVALID_LAST_EVENT_ID", str(exc), status_code=400) from exc

    # Validate ownership upfront (returns 404 if missing or owned by another user)
    initial = get_order_detail(db, current_user, order_id)
    initial_events = load_order_events_after(db, order_id, after_event_id=after_id)

    poll_session_factory = sessionmaker(
        bind=db.get_bind(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    async def event_generator():
        seen_ids: set[int] = set()
        terminal_sent = False
        sub_q = order_event_broker.subscribe(order_id)
        try:
            # 1. Replay missed persisted events in strict chronological order
            for ev in initial_events:
                if await request.is_disconnected():
                    return
                seen_ids.add(ev.id)
                payload = build_event_payload(ev)
                yield format_order_sse(payload)
                if payload.is_terminal:
                    terminal_sent = True

            if terminal_sent or initial.status in (OrderStatus.DELIVERED, OrderStatus.CANCELLED):
                return

            # 2. Wait for real-time broker pushes + bounded PostgreSQL catch-up (multi-worker safe)
            idle_ticks = 0
            for _ in range(120):
                if await request.is_disconnected():
                    return
                try:
                    pushed = await asyncio.to_thread(sub_q.get, True, 0.5)
                    idle_ticks = 0
                    eid = int(pushed.event_id)
                    if eid not in seen_ids:
                        seen_ids.add(eid)
                        yield format_order_sse(pushed)
                        if pushed.is_terminal:
                            return
                except queue.Empty:
                    idle_ticks += 1
                    # Every ~2s, check PostgreSQL for commits made by other workers
                    if idle_ticks % 4 == 0:
                        cursor = max(seen_ids) if seen_ids else after_id
                        with poll_session_factory() as poll_db:
                            fresh = load_order_events_after(poll_db, order_id, after_event_id=cursor)
                        for ev in fresh:
                            if ev.id in seen_ids:
                                continue
                            seen_ids.add(ev.id)
                            payload = build_event_payload(ev)
                            yield format_order_sse(payload)
                            if payload.is_terminal:
                                return
                    # Every ~10s, send keepalive comment
                    if idle_ticks % 20 == 0:
                        yield format_order_keepalive()
        finally:
            order_event_broker.unsubscribe(order_id, sub_q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
