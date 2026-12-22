"""Transactional Cart Management service (reusable by REST and future MCP)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import (
    Cart,
    CartItem,
    Dish,
    HighValueApproval,
    OrderConfirmation,
    Restaurant,
    User,
    UserProfile,
)
from app.policy.engine import (
    PolicyEvaluationResult,
    assert_cart_policies,
    assert_dish_policy,
    evaluate_cart_policies,
)
from app.policy.safety import EMPTY_ALLERGEN_NOTE, evaluate_dish_safety
from app.schemas.cart import (
    AddCartItemRequest,
    CartItemResponse,
    CartSnapshotResponse,
    UpdateCartItemRequest,
)
from app.schemas.catalogue import AvailabilityResponse
from app.services.availability_service import evaluate_availability
from app.services.eta_service import calculate_eta
from app.services.pricing_service import compute_cart_pricing
from app.services.profile_service import resolve_user_location

MAX_ITEM_QUANTITY = 50


def _ensure_cart_row(db: Session, user: User) -> None:
    """Ensure the user's single active cart row exists without modifying existing version/items."""
    stmt = pg_insert(Cart).values(user_id=user.id, version=1).on_conflict_do_nothing(index_elements=[Cart.user_id])
    db.execute(stmt)


def _get_locked_cart(db: Session, user: User) -> Cart:
    _ensure_cart_row(db, user)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    assert cart is not None
    return cart


def _get_profile(db: Session, user: User) -> UserProfile:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is None:
        raise AppError("PROFILE_NOT_FOUND", "User profile not found.", status_code=404)
    return profile


def _check_expected_version(cart: Cart, expected_version: int | None) -> None:
    if expected_version is not None and cart.version != expected_version:
        raise AppError(
            "CART_VERSION_CONFLICT",
            f"Cart version mismatch: expected {expected_version}, current {cart.version}.",
            status_code=409,
            details={"expected_version": expected_version, "current_version": cart.version},
        )


def _invalidate_pending_confirmations(db: Session, cart_id) -> None:
    """Invalidate all PENDING order confirmations and linked high-value approvals for cart_id."""
    pending_conf_ids = db.scalars(
        select(OrderConfirmation.id).where(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.status == "PENDING",
        )
    ).all()
    if pending_conf_ids:
        db.execute(
            update(OrderConfirmation)
            .where(OrderConfirmation.id.in_(pending_conf_ids))
            .values(status="INVALIDATED")
        )
        db.execute(
            update(HighValueApproval)
            .where(
                HighValueApproval.confirmation_id.in_(pending_conf_ids),
                HighValueApproval.status == "PENDING",
            )
            .values(status="INVALIDATED")
        )


def _build_availability(rest: Restaurant, *, at_time: datetime | None = None) -> AvailabilityResponse:
    settings = get_settings()
    ev = evaluate_availability(
        is_open_flag=rest.is_open,
        open_hours=rest.open_hours,
        clock_enforced=settings.enforce_open_hours_clock,
        at_time=at_time,
    )
    return AvailabilityResponse(
        status=ev.status,
        is_open_flag=ev.is_open_flag,
        is_within_open_hours=ev.is_within_open_hours,
        is_orderable=ev.is_orderable,
        timezone=ev.timezone,
        clock_enforced=ev.clock_enforced,
        evaluated_at=ev.evaluated_at,
        reason=ev.reason,
    )


def _enforce_restaurant_orderable_and_city(
    rest: Restaurant,
    profile: UserProfile,
    *,
    at_time: datetime | None = None,
) -> AvailabilityResponse:
    avail = _build_availability(rest, at_time=at_time)
    if not avail.is_orderable:
        raise AppError(
            "RESTAURANT_CLOSED",
            f"Restaurant {rest.name!r} is currently unavailable for orders ({avail.status}).",
            status_code=409,
            details={"restaurant_id": rest.id, "availability_status": avail.status},
        )
    if rest.city.lower() != profile.city.lower():
        raise AppError(
            "CITY_MISMATCH",
            f"Restaurant {rest.name!r} is in {rest.city}, which does not match your delivery city ({profile.city}).",
            status_code=409,
            details={"restaurant_city": rest.city, "profile_city": profile.city},
        )
    return avail


def _enforce_dish_safety(
    dish: Dish,
    restaurant: Restaurant,
    profile: UserProfile,
    user: User,
    *,
    acknowledge_uncertain_allergen: bool,
) -> None:
    assert_dish_policy(
        dish=dish,
        restaurant=restaurant,
        profile=profile,
        current_user=user,
        acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
    )


def _assert_resulting_cart_valid(
    db: Session,
    cart: Cart,
    user: User,
    profile: UserProfile,
    *,
    acknowledge_uncertain_allergen: bool,
) -> None:
    """Validate the complete resulting cart via centralized policy engine before commit.

    Rolls back the current transaction on any policy violation so failed mutations
    never persist item changes, price snapshot updates, or version increments.
    """
    settings = get_settings()
    db.flush()
    rows = db.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, Dish.id == CartItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(Dish.id.asc())
    ).all()
    raw_items = [
        (d.id, d.name, int(ci.unit_price_snapshot_inr), int(d.price_inr), int(ci.quantity))
        for ci, d, _ in rows
    ]
    pricing = compute_cart_pricing(
        raw_items,
        delivery_fee_inr=settings.delivery_fee_inr,
        tax_rate_bps=settings.tax_rate_bps,
    )
    try:
        assert_cart_policies(
            cart=cart,
            items_with_dishes=[(d, r) for _, d, r in rows],
            profile=profile,
            current_user=user,
            pricing=pricing,
            acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
        )
    except AppError:
        db.rollback()
        raise


def _build_cart_snapshot(
    db: Session,
    cart: Cart,
    profile: UserProfile,
    *,
    at_time: datetime | None = None,
) -> CartSnapshotResponse:
    settings = get_settings()
    cart_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.created_at.asc(), CartItem.dish_id.asc())
    ).all()

    if not cart_items or cart.restaurant_id is None:
        return CartSnapshotResponse(
            cart_id=cart.id,
            version=cart.version,
            subtotal_inr=0,
            delivery_fee_inr=0,
            tax_inr=0,
            grand_total_inr=0,
        )

    rest = db.get(Restaurant, cart.restaurant_id)
    assert rest is not None
    avail = _build_availability(rest, at_time=at_time)

    dish_ids = [ci.dish_id for ci in cart_items]
    dishes_map = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}

    raw_pricing_items: list[tuple[str, str, int, int, int]] = []
    meta_by_dish: dict[str, tuple[Dish, str]] = {}
    warnings: list[str] = []
    has_empty_allergens = False

    for ci in cart_items:
        dish = dishes_map[ci.dish_id]
        raw_pricing_items.append(
            (dish.id, dish.name, int(ci.unit_price_snapshot_inr), int(dish.price_inr), int(ci.quantity))
        )
        safety = evaluate_dish_safety(
            dish_name=dish.name,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_allergens=list(dish.allergens),
            profile_diet=profile.diet,
            excluded_allergens=list(profile.allergens),
        )
        if safety.allergen_metadata_status == "unknown_empty":
            has_empty_allergens = True
        meta_by_dish[dish.id] = (dish, safety.allergen_metadata_status)

    pricing = compute_cart_pricing(
        raw_pricing_items,
        delivery_fee_inr=settings.delivery_fee_inr,
        tax_rate_bps=settings.tax_rate_bps,
    )

    if pricing.price_changed:
        warnings.append("One or more item prices changed since being added to your cart.")
    if has_empty_allergens:
        warnings.append(EMPTY_ALLERGEN_NOTE)
    if not avail.is_orderable:
        warnings.append(f"Restaurant is currently unavailable ({avail.status}).")

    items_resp: list[CartItemResponse] = []
    for p_item in pricing.items:
        dish, meta_status = meta_by_dish[p_item.dish_id]
        items_resp.append(
            CartItemResponse(
                dish_id=dish.id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens),
                allergen_metadata_status=meta_status,  # type: ignore[arg-type]
                unit_price_inr=p_item.live_unit_price_inr,
                previous_unit_price_inr=p_item.snapshot_unit_price_inr if p_item.price_changed else None,
                quantity=p_item.quantity,
                line_total_inr=p_item.line_total_inr,
                prep_minutes=int(dish.prep_minutes),
            )
        )

    origin = resolve_user_location(db, profile)
    max_prep = max(int(dishes_map[ci.dish_id].prep_minutes) for ci in cart_items)
    eta_minutes, _, _ = calculate_eta(rest.lat, rest.lng, origin.lat, origin.lng, max_prep)

    return CartSnapshotResponse(
        cart_id=cart.id,
        version=cart.version,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        restaurant_city=rest.city,
        is_open=rest.is_open,
        availability=avail,
        items=items_resp,
        subtotal_inr=pricing.subtotal_inr,
        delivery_fee_inr=pricing.delivery_fee_inr,
        tax_inr=pricing.tax_inr,
        grand_total_inr=pricing.grand_total_inr,
        eta_minutes=eta_minutes,
        location_source=origin.location_source,
        price_changed=pricing.price_changed,
        price_deltas=pricing.price_deltas,
        warnings=warnings,
    )


def get_cart(db: Session, user: User) -> CartSnapshotResponse:
    """Retrieve active cart snapshot without mutating existing items, snapshots, or version."""
    profile = _get_profile(db, user)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        _ensure_cart_row(db, user)
        db.commit()
        cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
        assert cart is not None
    return _build_cart_snapshot(db, cart, profile)


def add_item_to_cart(
    db: Session,
    user: User,
    payload: AddCartItemRequest,
    *,
    allow_uncertain_ack: bool = True,
) -> CartSnapshotResponse:
    """Add a dish to the user's cart with atomic locking, version bump, and strict safety checks."""
    profile = _get_profile(db, user)
    dish = db.get(Dish, payload.dish_id)
    if dish is None:
        raise AppError("DISH_NOT_FOUND", f"Dish {payload.dish_id!r} not found.", status_code=404)

    rest = db.get(Restaurant, dish.restaurant_id)
    if rest is None:
        raise AppError("RESTAURANT_NOT_FOUND", f"Restaurant {dish.restaurant_id!r} not found.", status_code=404)

    ack = payload.acknowledge_uncertain_allergen if allow_uncertain_ack else False

    cart = _get_locked_cart(db, user)
    _check_expected_version(cart, payload.expected_version)

    _enforce_restaurant_orderable_and_city(rest, profile)
    _enforce_dish_safety(dish, rest, profile, user, acknowledge_uncertain_allergen=ack)

    if cart.restaurant_id is not None and cart.restaurant_id != rest.id:
        if not payload.replace_cart:
            raise AppError(
                "CART_RESTAURANT_CONFLICT",
                f"Active cart contains items from {cart.restaurant_id}. Set replace_cart=true to switch restaurants.",
                status_code=409,
                details={"current_restaurant_id": cart.restaurant_id, "requested_restaurant_id": rest.id},
            )
        db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = rest.id
    elif cart.restaurant_id is None:
        cart.restaurant_id = rest.id

    existing_item = db.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
    )
    if existing_item is not None:
        new_qty = existing_item.quantity + payload.quantity
        if new_qty > MAX_ITEM_QUANTITY:
            raise AppError(
                "INVALID_QUANTITY",
                f"Combined quantity {new_qty} exceeds maximum limit of {MAX_ITEM_QUANTITY}.",
                status_code=400,
                details={"existing_quantity": existing_item.quantity, "max_quantity": MAX_ITEM_QUANTITY},
            )
        existing_item.quantity = new_qty
        # Only reprice the explicitly added item; untouched items keep their original snapshots.
        existing_item.unit_price_snapshot_inr = int(dish.price_inr)
    else:
        if payload.quantity > MAX_ITEM_QUANTITY:
            raise AppError(
                "INVALID_QUANTITY",
                f"Quantity {payload.quantity} exceeds maximum limit of {MAX_ITEM_QUANTITY}.",
                status_code=400,
            )
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=payload.quantity,
                unit_price_snapshot_inr=int(dish.price_inr),
            )
        )

    _assert_resulting_cart_valid(db, cart, user, profile, acknowledge_uncertain_allergen=ack)
    cart.version += 1
    _invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _build_cart_snapshot(db, cart, profile)


def update_cart_item_quantity(
    db: Session,
    user: User,
    dish_id: str,
    payload: UpdateCartItemRequest,
) -> CartSnapshotResponse:
    """Update a cart item's quantity (0 removes it). Preserves untouched items' price snapshots."""
    profile = _get_profile(db, user)
    cart = _get_locked_cart(db, user)
    _check_expected_version(cart, payload.expected_version)

    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
    if item is None:
        raise AppError("CART_ITEM_NOT_FOUND", f"Dish {dish_id!r} is not in your cart.", status_code=404)

    if payload.quantity == 0:
        db.delete(item)
        db.flush()
        remaining = db.scalars(select(CartItem.id).where(CartItem.cart_id == cart.id)).first()
        if remaining is None:
            cart.restaurant_id = None
    else:
        dish = db.get(Dish, dish_id)
        if dish is None:
            raise AppError("DISH_NOT_FOUND", f"Dish {dish_id!r} not found.", status_code=404)
        rest = db.get(Restaurant, dish.restaurant_id)
        if rest is None:
            raise AppError("RESTAURANT_NOT_FOUND", f"Restaurant {dish.restaurant_id!r} not found.", status_code=404)
        _enforce_restaurant_orderable_and_city(rest, profile)
        # Re-evaluate dietary AND allergen compatibility through centralized policy engine on PATCH.
        # PATCH does not accept acknowledge_uncertain_allergen overrides.
        _enforce_dish_safety(dish, rest, profile, user, acknowledge_uncertain_allergen=False)
        item.quantity = payload.quantity
        # Explicitly modified item refreshes its snapshot; untouched items keep original snapshots.
        item.unit_price_snapshot_inr = int(dish.price_inr)
        # Validate the COMPLETE resulting cart before committing (PATCH never accepts uncertainty ack).
        _assert_resulting_cart_valid(db, cart, user, profile, acknowledge_uncertain_allergen=False)

    cart.version += 1
    _invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _build_cart_snapshot(db, cart, profile)


def evaluate_cart_for_preview(
    db: Session,
    user: User,
    *,
    explicit_max_budget_inr: int | None = None,
    acknowledge_uncertain_allergen: bool = False,
) -> PolicyEvaluationResult:
    """Read-only batch policy evaluation for cart preview readiness (Stage 8.6).

    Never mutates cart items, price snapshots, cart version, or confirmation rows.
    """
    settings = get_settings()
    profile = _get_profile(db, user)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        empty_pricing = compute_cart_pricing([], delivery_fee_inr=settings.delivery_fee_inr, tax_rate_bps=settings.tax_rate_bps)
        placeholder = Cart(user_id=user.id, restaurant_id=None, version=1)
        return evaluate_cart_policies(
            cart=placeholder,
            items_with_dishes=[],
            profile=profile,
            current_user=user,
            pricing=empty_pricing,
            explicit_max_budget_inr=explicit_max_budget_inr,
            acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
        )

    rows = db.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, Dish.id == CartItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(Dish.id.asc())
    ).all()
    raw_items = [
        (d.id, d.name, int(ci.unit_price_snapshot_inr), int(d.price_inr), int(ci.quantity))
        for ci, d, _ in rows
    ]
    pricing = compute_cart_pricing(
        raw_items,
        delivery_fee_inr=settings.delivery_fee_inr,
        tax_rate_bps=settings.tax_rate_bps,
    )
    items_with_dishes = [(d, r) for _, d, r in rows]
    return evaluate_cart_policies(
        cart=cart,
        items_with_dishes=items_with_dishes,
        profile=profile,
        current_user=user,
        pricing=pricing,
        explicit_max_budget_inr=explicit_max_budget_inr,
        acknowledge_uncertain_allergen=acknowledge_uncertain_allergen,
    )


def remove_cart_item(
    db: Session,
    user: User,
    dish_id: str,
    *,
    expected_version: int | None = None,
) -> CartSnapshotResponse:
    """Remove a single dish from the user's cart."""
    return update_cart_item_quantity(
        db,
        user,
        dish_id,
        UpdateCartItemRequest(quantity=0, expected_version=expected_version),
    )


def clear_cart(
    db: Session,
    user: User,
    *,
    expected_version: int | None = None,
) -> CartSnapshotResponse:
    """Empty the user's cart while retaining the cart row and incrementing version."""
    profile = _get_profile(db, user)
    cart = _get_locked_cart(db, user)
    _check_expected_version(cart, expected_version)

    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    _invalidate_pending_confirmations(db, cart.id)
    db.commit()
    db.refresh(cart)
    return _build_cart_snapshot(db, cart, profile)
