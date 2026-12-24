"""Transactional Order Confirmation, High-Value Approval & Placement Service (Stage 9).

Global deadlock-free row locking order:
    1. order_confirmations (FOR UPDATE)
    2. carts (FOR UPDATE)
    3. high_value_approvals (FOR UPDATE)
    4. orders (FOR UPDATE — cancel / simulator)

Security invariants:
- Raw confirmation and high-value approval tokens are generated with secrets.token_urlsafe(32),
  returned exactly once, and NEVER stored or logged. Only SHA-256 hex digests are persisted.
- Hash checks use constant-time hmac.compare_digest().
- All safety policies (Stage 8 engine) and restaurant availability are revalidated inside
  the placement transaction with acknowledge_uncertain_allergen=False (fail closed).
- Price drift between preview and placement commits invalidation of the confirmation and
  returns 409 PRICE_CHANGED so a stale approval can never charge a changed total.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import ConfirmationStatus, OrderStatus
from app.core.errors import AppError
from app.db.models import (
    Address,
    AuditLog,
    Cart,
    CartItem,
    Dish,
    HighValueApproval,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    Restaurant,
    User,
    UserProfile,
)
from app.policy.budget_policy import requires_high_value_approval
from app.policy.engine import assert_cart_policies
from app.schemas.order import (
    HighValueApprovalRequest,
    HighValueApprovalResponse,
    OrderDetailResponse,
    OrderItemResponse,
    OrderListResponse,
    OrderPreviewItemResponse,
    OrderPreviewResponse,
    OrderStatusEventResponse,
    OrderSummaryResponse,
    PlaceOrderRequest,
)
from app.services.cart_service import (
    _enforce_restaurant_orderable_and_city,
    _get_locked_cart,
    _get_profile,
    _invalidate_pending_confirmations,
)
from app.services.eta_service import calculate_eta
from app.services.order_events import publish_order_events_after_commit
from app.services.pricing_service import compute_cart_pricing
from app.services.profile_service import resolve_user_location
from app.services.simulator_service import next_due_timestamp


def generate_secure_token() -> str:
    return secrets.token_urlsafe(32)


def hash_secure_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _utc_now(now: datetime | None) -> datetime:
    eval_now = now if now is not None else datetime.now(UTC)
    if eval_now.tzinfo is None or eval_now.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")
    return eval_now


def _write_audit(
    db: Session,
    *,
    user_id: uuid.UUID,
    action: str,
    resource_type: str,
    resource_id: str | None,
    outcome: str,
    metadata: dict[str, object] | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            metadata_=metadata or {},
        )
    )


def _get_constraint_name(exc: IntegrityError) -> str | None:
    """Extract PostgreSQL constraint name from psycopg IntegrityError if present."""
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _snapshot_delivery_address(db: Session, profile: UserProfile) -> str | None:
    """Capture an immutable text snapshot of the user's default address at placement time."""
    if profile.default_address_id is None:
        return None
    addr = db.scalar(
        select(Address).where(
            Address.id == profile.default_address_id,
            Address.user_id == profile.user_id,
        )
    )
    if addr is None:
        return None
    return f"{addr.label}: {addr.street_line}, {addr.city}"


def _load_cart_rows(db: Session, cart_id: uuid.UUID) -> list[tuple[CartItem, Dish, Restaurant]]:
    rows = db.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, Dish.id == CartItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(CartItem.cart_id == cart_id)
        .order_by(Dish.id.asc())
    ).all()
    return [(ci, d, r) for ci, d, r in rows]


def _resolve_order_eta_and_location(
    db: Session,
    profile: UserProfile,
    rest: Restaurant,
    dishes: list[Dish],
) -> tuple[int, str, float, float]:
    loc = resolve_user_location(db, profile)
    max_prep = max(int(d.prep_minutes) for d in dishes)
    eta_minutes, _, _ = calculate_eta(
        rest_lat=rest.lat,
        rest_lng=rest.lng,
        user_lat=loc.lat,
        user_lng=loc.lng,
        prep_minutes=max_prep,
    )
    return eta_minutes, loc.location_source, loc.lat, loc.lng


def preview_order(
    db: Session,
    user: User,
    *,
    explicit_max_budget_inr: int | None = None,
    at_time: datetime | None = None,
    now: datetime | None = None,
) -> OrderPreviewResponse:
    """Create a fresh single-use OrderConfirmation bound to user, cart, version, total, and expiry."""
    settings = get_settings()
    eval_now = _utc_now(now)
    profile = _get_profile(db, user)
    cart = _get_locked_cart(db, user)

    rows = _load_cart_rows(db, cart.id)
    if not rows:
        raise AppError("CART_EMPTY", "Your cart is empty.", status_code=400)

    rest = rows[0][2]
    _enforce_restaurant_orderable_and_city(rest, profile, at_time=at_time)

    raw_items = [
        (d.id, d.name, int(ci.unit_price_snapshot_inr), int(d.price_inr), int(ci.quantity))
        for ci, d, _ in rows
    ]
    pricing = compute_cart_pricing(
        raw_items,
        delivery_fee_inr=settings.delivery_fee_inr,
        tax_rate_bps=settings.tax_rate_bps,
    )

    policy_result = assert_cart_policies(
        cart=cart,
        items_with_dishes=[(d, r) for _, d, r in rows],
        profile=profile,
        current_user=user,
        pricing=pricing,
        explicit_max_budget_inr=explicit_max_budget_inr,
        acknowledge_uncertain_allergen=False,
    )

    if pricing.price_changed:
        for ci, d, _ in rows:
            ci.unit_price_snapshot_inr = int(d.price_inr)
        cart.version += 1

    # Invalidate older PENDING confirmations/approvals so only the latest preview is active.
    _invalidate_pending_confirmations(db, cart.id)

    eta_minutes, location_source, _, _ = _resolve_order_eta_and_location(
        db, profile, rest, [d for _, d, _ in rows]
    )
    needs_hv = requires_high_value_approval(pricing.grand_total_inr)
    raw_token = generate_secure_token()
    expires_at = eval_now + timedelta(minutes=settings.confirmation_ttl_minutes)

    conf = OrderConfirmation(
        token_hash=hash_secure_token(raw_token),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=rest.id,
        subtotal_inr=pricing.subtotal_inr,
        delivery_fee_inr=pricing.delivery_fee_inr,
        tax_inr=pricing.tax_inr,
        grand_total_inr=pricing.grand_total_inr,
        eta_minutes=eta_minutes,
        location_source=location_source,
        requires_high_value_approval=needs_hv,
        status=ConfirmationStatus.PENDING,
        expires_at=expires_at,
    )
    db.add(conf)
    db.flush()

    _write_audit(
        db,
        user_id=user.id,
        action="order_preview",
        resource_type="order_confirmation",
        resource_id=str(conf.id),
        outcome="allowed",
        metadata={
            "cart_version": cart.version,
            "grand_total_inr": pricing.grand_total_inr,
            "requires_high_value_approval": needs_hv,
            "price_changed": pricing.price_changed,
        },
    )
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=raw_token,
        cart_version=cart.version,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        delivery_city=profile.city,
        items=[
            OrderPreviewItemResponse(
                dish_id=it.dish_id,
                name=it.name,
                quantity=it.quantity,
                unit_price_inr=it.live_unit_price_inr,
                line_total_inr=it.line_total_inr,
            )
            for it in pricing.items
        ],
        subtotal_inr=pricing.subtotal_inr,
        delivery_fee_inr=pricing.delivery_fee_inr,
        tax_inr=pricing.tax_inr,
        grand_total_inr=pricing.grand_total_inr,
        eta_minutes=eta_minutes,
        location_source=location_source,
        requires_high_value_approval=needs_hv,
        price_changed=pricing.price_changed,
        price_deltas=pricing.price_deltas,
        expires_at=expires_at,
        warnings=policy_result.warnings,
    )


def issue_high_value_approval(
    db: Session,
    user: User,
    payload: HighValueApprovalRequest,
    *,
    now: datetime | None = None,
) -> HighValueApprovalResponse:
    """Issue a distinct, single-use high-value approval token (REST-only, non-MCP)."""
    settings = get_settings()
    eval_now = _utc_now(now)
    token_hash = hash_secure_token(payload.confirmation_id)

    conf = db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.token_hash == token_hash)
        .with_for_update()
    )
    if conf is None or conf.user_id != user.id:
        raise AppError("CONFIRMATION_INVALID", "Order confirmation is invalid.", status_code=409)
    if conf.status == ConfirmationStatus.CONSUMED:
        raise AppError("CONFIRMATION_ALREADY_USED", "Order confirmation has already been used.", status_code=409)
    if conf.status == ConfirmationStatus.INVALIDATED:
        raise AppError("CONFIRMATION_STALE", "Order confirmation is no longer valid.", status_code=409)
    if conf.status == ConfirmationStatus.EXPIRED or conf.expires_at <= eval_now:
        conf.status = ConfirmationStatus.EXPIRED
        db.commit()
        raise AppError("CONFIRMATION_EXPIRED", "Order confirmation has expired.", status_code=409)

    if not requires_high_value_approval(conf.grand_total_inr):
        raise AppError(
            "HIGH_VALUE_NOT_REQUIRED",
            "High-value approval is only required for orders strictly greater than Rs. 2,000.",
            status_code=409,
        )

    cart = db.scalar(select(Cart).where(Cart.id == conf.cart_id).with_for_update())
    if (
        cart is None
        or cart.user_id != user.id
        or cart.version != conf.cart_version
        or cart.restaurant_id != conf.restaurant_id
    ):
        conf.status = ConfirmationStatus.INVALIDATED
        db.commit()
        raise AppError("CONFIRMATION_STALE", "Cart changed after order preview.", status_code=409)

    rows = _load_cart_rows(db, cart.id)
    if not rows:
        conf.status = ConfirmationStatus.INVALIDATED
        db.commit()
        raise AppError("CONFIRMATION_STALE", "Cart is empty.", status_code=409)

    profile = _get_profile(db, user)
    rest = rows[0][2]
    _enforce_restaurant_orderable_and_city(rest, profile)

    raw_items = [
        (d.id, d.name, int(ci.unit_price_snapshot_inr), int(d.price_inr), int(ci.quantity))
        for ci, d, _ in rows
    ]
    pricing = compute_cart_pricing(
        raw_items,
        delivery_fee_inr=settings.delivery_fee_inr,
        tax_rate_bps=settings.tax_rate_bps,
    )
    if pricing.price_changed or pricing.grand_total_inr != conf.grand_total_inr:
        for ci, d, _ in rows:
            ci.unit_price_snapshot_inr = int(d.price_inr)
        cart.version += 1
        _invalidate_pending_confirmations(db, cart.id)
        db.commit()
        raise AppError(
            "PRICE_CHANGED",
            "Dish prices changed after preview. Please request a fresh order preview before approving.",
            status_code=409,
            details={"price_deltas": [pd.model_dump() for pd in pricing.price_deltas]},
        )

    assert_cart_policies(
        cart=cart,
        items_with_dishes=[(d, r) for _, d, r in rows],
        profile=profile,
        current_user=user,
        pricing=pricing,
        acknowledge_uncertain_allergen=False,
    )

    if payload.expected_total_inr != pricing.grand_total_inr:
        raise AppError(
            "HIGH_VALUE_TOTAL_MISMATCH",
            "Provided expected_total_inr does not match the authoritative server-calculated order total.",
            status_code=409,
            details={
                "expected_total_inr": payload.expected_total_inr,
                "authoritative_total_inr": pricing.grand_total_inr,
            },
        )

    existing = db.scalar(
        select(HighValueApproval).where(HighValueApproval.confirmation_id == conf.id)
    )
    if existing is not None:
        raise AppError(
            "HIGH_VALUE_APPROVAL_ALREADY_EXISTS",
            "A high-value approval has already been issued for this confirmation.",
            status_code=409,
        )

    raw_hv_token = generate_secure_token()
    expires_at = eval_now + timedelta(minutes=settings.confirmation_ttl_minutes)
    hv = HighValueApproval(
        approval_token_hash=hash_secure_token(raw_hv_token),
        user_id=user.id,
        confirmation_id=conf.id,
        cart_version=conf.cart_version,
        approved_total_inr=conf.grand_total_inr,
        status=ConfirmationStatus.PENDING,
        expires_at=expires_at,
    )
    db.add(hv)
    db.flush()

    _write_audit(
        db,
        user_id=user.id,
        action="high_value_approval_issued",
        resource_type="high_value_approval",
        resource_id=str(hv.id),
        outcome="allowed",
        metadata={
            "confirmation_id": str(conf.id),
            "approved_total_inr": conf.grand_total_inr,
            "cart_version": conf.cart_version,
        },
    )
    db.commit()

    return HighValueApprovalResponse(
        high_value_approval_token=raw_hv_token,
        approved_total_inr=conf.grand_total_inr,
        cart_version=conf.cart_version,
        expires_at=expires_at,
    )


def _build_order_detail(db: Session, order: Order) -> OrderDetailResponse:
    rest = db.get(Restaurant, order.restaurant_id)
    rest_name = rest.name if rest is not None else order.restaurant_id
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id.asc())
    ).all()
    events = db.scalars(
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order.id)
        .order_by(OrderStatusEvent.id.asc())
    ).all()
    return OrderDetailResponse(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=rest_name,
        status=order.status,
        subtotal_inr=order.subtotal_inr,
        delivery_fee_inr=order.delivery_fee_inr,
        tax_inr=order.tax_inr,
        grand_total_inr=order.grand_total_inr,
        eta_minutes=order.eta_minutes,
        delivery_city=order.delivery_city,
        delivery_address_snapshot=order.delivery_address_snapshot,
        location_source=order.location_source,
        high_value_approved=order.high_value_approved,
        cancelled_reason=order.cancelled_reason,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[
            OrderItemResponse(
                dish_id=it.dish_id,
                dish_name_snapshot=it.dish_name_snapshot,
                veg_type_snapshot=it.veg_type_snapshot,
                jain_friendly_snapshot=it.jain_friendly_snapshot,
                allergens_snapshot=list(it.allergens_snapshot),
                unit_price_inr=it.unit_price_inr,
                quantity=it.quantity,
                line_total_inr=it.line_total_inr,
            )
            for it in items
        ],
        timeline=[
            OrderStatusEventResponse(
                from_status=ev.from_status,
                to_status=ev.to_status,
                actor=ev.actor,
                note=ev.note,
                created_at=ev.created_at,
            )
            for ev in events
        ],
    )


def place_order(
    db: Session,
    user: User,
    payload: PlaceOrderRequest,
    *,
    idempotency_key: str,
    at_time: datetime | None = None,
    now: datetime | None = None,
) -> tuple[OrderDetailResponse, bool]:
    """Atomically validate confirmation (+ HV approval), revalidate safety, and place order.

    Returns (OrderDetailResponse, is_replay).
    """
    settings = get_settings()
    eval_now = _utc_now(now)
    key = idempotency_key.strip()
    if not key or len(key) > 128:
        raise AppError("MISSING_IDEMPOTENCY_KEY", "A valid Idempotency-Key header is required.", status_code=400)

    # Idempotent replay check (strictly scoped to authenticated user)
    existing_order = db.scalar(
        select(Order).where(Order.user_id == user.id, Order.idempotency_key == key)
    )
    if existing_order is not None:
        return _build_order_detail(db, existing_order), True

    # Lock order: 1. order_confirmations -> 2. carts -> 3. high_value_approvals
    conf = db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.token_hash == hash_secure_token(payload.confirmation_id))
        .with_for_update()
    )
    if conf is None or conf.user_id != user.id:
        raise AppError("CONFIRMATION_INVALID", "Order confirmation is invalid.", status_code=409)
    if conf.status == ConfirmationStatus.CONSUMED:
        raise AppError("CONFIRMATION_ALREADY_USED", "Order confirmation has already been used.", status_code=409)
    if conf.status == ConfirmationStatus.INVALIDATED:
        raise AppError("CONFIRMATION_STALE", "Order confirmation is no longer valid.", status_code=409)
    if conf.status == ConfirmationStatus.EXPIRED or conf.expires_at <= eval_now:
        conf.status = ConfirmationStatus.EXPIRED
        db.commit()
        raise AppError("CONFIRMATION_EXPIRED", "Order confirmation has expired.", status_code=409)

    cart = db.scalar(select(Cart).where(Cart.id == conf.cart_id).with_for_update())
    if (
        cart is None
        or cart.user_id != user.id
        or cart.version != conf.cart_version
        or cart.restaurant_id != conf.restaurant_id
    ):
        raise AppError("CONFIRMATION_STALE", "Cart changed after order preview.", status_code=409)

    rows = _load_cart_rows(db, cart.id)
    if not rows:
        raise AppError("CONFIRMATION_STALE", "Cart is empty.", status_code=409)

    profile = _get_profile(db, user)
    rest = rows[0][2]
    _enforce_restaurant_orderable_and_city(rest, profile, at_time=at_time)

    raw_items = [
        (d.id, d.name, int(ci.unit_price_snapshot_inr), int(d.price_inr), int(ci.quantity))
        for ci, d, _ in rows
    ]
    pricing = compute_cart_pricing(
        raw_items,
        delivery_fee_inr=settings.delivery_fee_inr,
        tax_rate_bps=settings.tax_rate_bps,
    )

    if pricing.price_changed or pricing.grand_total_inr != conf.grand_total_inr:
        for ci, d, _ in rows:
            ci.unit_price_snapshot_inr = int(d.price_inr)
        cart.version += 1
        _invalidate_pending_confirmations(db, cart.id)
        db.commit()
        raise AppError(
            "PRICE_CHANGED",
            "Dish prices changed after preview. Please request a fresh order preview and approve the new total.",
            status_code=409,
            details={"price_deltas": [pd.model_dump() for pd in pricing.price_deltas]},
        )

    assert_cart_policies(
        cart=cart,
        items_with_dishes=[(d, r) for _, d, r in rows],
        profile=profile,
        current_user=user,
        pricing=pricing,
        explicit_max_budget_inr=payload.explicit_max_budget_inr,
        acknowledge_uncertain_allergen=False,
    )

    hv_approval: HighValueApproval | None = None
    if requires_high_value_approval(pricing.grand_total_inr):
        if not payload.high_value_approval_token:
            raise AppError(
                "HIGH_VALUE_APPROVAL_REQUIRED",
                "Orders strictly greater than Rs. 2,000 require explicit high-value approval.",
                status_code=409,
                details={"grand_total_inr": pricing.grand_total_inr},
            )
        hv_approval = db.scalar(
            select(HighValueApproval)
            .where(HighValueApproval.confirmation_id == conf.id)
            .with_for_update()
        )
        supplied_hash = hash_secure_token(payload.high_value_approval_token)
        if (
            hv_approval is None
            or not hmac.compare_digest(supplied_hash, hv_approval.approval_token_hash)
            or hv_approval.user_id != user.id
            or hv_approval.status != ConfirmationStatus.PENDING
            or hv_approval.cart_version != cart.version
            or hv_approval.approved_total_inr != pricing.grand_total_inr
            or hv_approval.expires_at <= eval_now
        ):
            raise AppError(
                "HIGH_VALUE_APPROVAL_INVALID",
                "High-value approval token is invalid, expired, consumed, or does not match this order.",
                status_code=409,
            )

    eta_minutes, location_source, lat, lng = _resolve_order_eta_and_location(
        db, profile, rest, [d for _, d, _ in rows]
    )

    order = Order(
        user_id=user.id,
        restaurant_id=rest.id,
        confirmation_id=conf.id,
        high_value_approval_id=hv_approval.id if hv_approval is not None else None,
        idempotency_key=key,
        status=OrderStatus.PLACED,
        subtotal_inr=pricing.subtotal_inr,
        delivery_fee_inr=pricing.delivery_fee_inr,
        tax_inr=pricing.tax_inr,
        grand_total_inr=pricing.grand_total_inr,
        eta_minutes=eta_minutes,
        delivery_city=profile.city,
        delivery_address_snapshot=_snapshot_delivery_address(db, profile),
        delivery_lat=lat,
        delivery_lng=lng,
        location_source=location_source,
        high_value_approved=(hv_approval is not None),
        next_transition_at=next_due_timestamp(OrderStatus.PLACED, eval_now),
        created_at=eval_now,
        updated_at=eval_now,
    )
    db.add(order)

    try:
        db.flush()
        for ci, d, _ in rows:
            unit_price = int(d.price_inr)
            qty = int(ci.quantity)
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=d.id,
                    dish_name_snapshot=d.name,
                    veg_type_snapshot=d.veg_type,
                    jain_friendly_snapshot=bool(d.jain_friendly),
                    allergens_snapshot=list(d.allergens),
                    unit_price_inr=unit_price,
                    quantity=qty,
                    line_total_inr=unit_price * qty,
                )
            )

        db.add(
            OrderStatusEvent(
                order_id=order.id,
                from_status=None,
                to_status=OrderStatus.PLACED,
                actor="user",
                note="Order placed",
                created_at=eval_now,
            )
        )

        conf.status = ConfirmationStatus.CONSUMED
        conf.consumed_at = eval_now
        if hv_approval is not None:
            hv_approval.status = ConfirmationStatus.CONSUMED
            hv_approval.consumed_at = eval_now
        # Flush CONSUMED status before bulk-invalidating any other PENDING confirmations for this cart.
        db.flush()

        db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None
        cart.version += 1
        _invalidate_pending_confirmations(db, cart.id)

        _write_audit(
            db,
            user_id=user.id,
            action="order_placed",
            resource_type="order",
            resource_id=str(order.id),
            outcome="allowed",
            metadata={
                "restaurant_id": rest.id,
                "grand_total_inr": pricing.grand_total_inr,
                "high_value_approved": hv_approval is not None,
            },
        )
        db.commit()
    except IntegrityError as exc:
        constraint = _get_constraint_name(exc)
        db.rollback()
        if constraint == "uq_orders_user_idempotency":
            replay = db.scalar(
                select(Order).where(Order.user_id == user.id, Order.idempotency_key == key)
            )
            if replay is not None:
                return _build_order_detail(db, replay), True
        if constraint in {"uq_orders_confirmation_id", "orders_confirmation_id_key"}:
            raise AppError(
                "CONFIRMATION_ALREADY_USED",
                "Order confirmation has already been used.",
                status_code=409,
            ) from exc
        if constraint in {"uq_orders_high_value_approval_id", "orders_high_value_approval_id_key"}:
            raise AppError(
                "HIGH_VALUE_APPROVAL_INVALID",
                "High-value approval token has already been used.",
                status_code=409,
            ) from exc
        raise

    db.refresh(order)
    return _build_order_detail(db, order), False


def list_orders(
    db: Session,
    user: User,
    *,
    page: int = 1,
    page_size: int = 20,
) -> OrderListResponse:
    total = int(db.scalar(select(func.count(Order.id)).where(Order.user_id == user.id)) or 0)
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    rest_ids = {o.restaurant_id for o in orders}
    rest_map = (
        {r.id: r.name for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()}
        if rest_ids
        else {}
    )
    return OrderListResponse(
        items=[
            OrderSummaryResponse(
                order_id=o.id,
                restaurant_id=o.restaurant_id,
                restaurant_name=rest_map.get(o.restaurant_id, o.restaurant_id),
                status=o.status,
                subtotal_inr=o.subtotal_inr,
                delivery_fee_inr=o.delivery_fee_inr,
                tax_inr=o.tax_inr,
                grand_total_inr=o.grand_total_inr,
                eta_minutes=o.eta_minutes,
                delivery_city=o.delivery_city,
                delivery_address_snapshot=o.delivery_address_snapshot,
                location_source=o.location_source,
                high_value_approved=o.high_value_approved,
                cancelled_reason=o.cancelled_reason,
                created_at=o.created_at,
                updated_at=o.updated_at,
            )
            for o in orders
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_order_detail(db: Session, user: User, order_id: uuid.UUID) -> OrderDetailResponse:
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found.", status_code=404)
    return _build_order_detail(db, order)


def cancel_order(
    db: Session,
    user: User,
    order_id: uuid.UUID,
    *,
    reason: str,
    now: datetime | None = None,
) -> OrderDetailResponse:
    """Cancel an owned order atomically if and only if status is PLACED or ACCEPTED."""
    eval_now = _utc_now(now)
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update()
    )
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found.", status_code=404)

    if order.status not in (OrderStatus.PLACED, OrderStatus.ACCEPTED):
        raise AppError(
            "ORDER_NOT_CANCELLABLE",
            f"Order in status {order.status.value} cannot be cancelled.",
            status_code=409,
        )

    from_status = order.status
    order.status = OrderStatus.CANCELLED
    order.next_transition_at = None
    order.cancelled_reason = reason
    order.updated_at = eval_now

    cancelled_ev = db.scalars(
        pg_insert(OrderStatusEvent)
        .values(
            order_id=order.id,
            from_status=from_status,
            to_status=OrderStatus.CANCELLED,
            actor="user",
            note=reason,
            created_at=eval_now,
        )
        .on_conflict_do_nothing(index_elements=["order_id", "to_status"])
        .returning(OrderStatusEvent)
    ).first()
    _write_audit(
        db,
        user_id=user.id,
        action="order_cancelled",
        resource_type="order",
        resource_id=str(order.id),
        outcome="allowed",
        metadata={"from_status": from_status.value, "reason": reason},
    )
    db.commit()
    if cancelled_ev is not None:
        publish_order_events_after_commit([cancelled_ev])
    db.refresh(order)
    return _build_order_detail(db, order)
