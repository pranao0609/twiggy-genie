"""Authenticated REST API routes for Stage 9 Order Confirmation, Placement & Lifecycle."""

from __future__ import annotations

import asyncio
import json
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE stream emitting order status updates until DELIVERED, CANCELLED, or disconnect."""
    # Validate ownership upfront (returns 404 if missing or owned by another user)
    initial = get_order_detail(db, current_user, order_id)
    # Bind polling sessions to the same engine as the injected `db` so test overrides work seamlessly.
    poll_session_factory = sessionmaker(
        bind=db.get_bind(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    async def event_generator():
        last_status: OrderStatus | None = None
        current = initial
        for _ in range(60):
            if await request.is_disconnected():
                break
            if current.status != last_status:
                last_status = current.status
                data = json.dumps(
                    {
                        "order_id": str(current.order_id),
                        "status": current.status.value,
                        "updated_at": current.updated_at.isoformat(),
                    }
                )
                yield f"event: status_update\ndata: {data}\n\n"
            if current.status in (OrderStatus.DELIVERED, OrderStatus.CANCELLED):
                break
            await asyncio.sleep(2)
            if await request.is_disconnected():
                break
            with poll_session_factory() as poll_db:
                current = get_order_detail(poll_db, current_user, order_id)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
