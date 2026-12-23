"""Deterministic Preference Memory & Completed Order History Service (Stage 15 — G2).

Memory precedence (highest to lowest):
1. Current backend-enforced safety policies (dietary, allergen, availability).
2. Current explicit UserProfile settings (diet, allergens, city, budget_inr).
3. Explicit user preference corrections (source='explicit' in user_preferences).
4. Inferred historical preferences (source='inferred' in user_preferences).
5. Generic recommendation defaults.

Aggregation rules:
- ONLY orders with status == OrderStatus.DELIVERED contribute to purchase history.
- Frequently ordered dish: >= 2 distinct completed orders containing that dish.
- Favourite restaurant: >= 2 completed orders at that restaurant.
- Preferred cuisine: >= 2 completed orders with that cuisine.
- Spice preference: inferred from >= 2 completed orders with dish spice metadata.
- Recomputing inferred preferences directly from completed orders makes refresh idempotent
  (mathematically impossible to double-count the same completed order) and NEVER overwrites
  rows where source == 'explicit'.
- Restaurant descriptions are NEVER read or stored into memory.
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import OrderStatus
from app.core.errors import AppError
from app.db.models import Dish, Order, OrderItem, OrderStatusEvent, Restaurant, User, UserPreference
from app.policy.safety import evaluate_dish_safety
from app.schemas.preferences import (
    FavoritesHistoryResponse,
    FavouriteRestaurantItem,
    FrequentDishItem,
    HistoricalOrderDetail,
    HistoricalOrderItemSummary,
    HistoricalOrderSummary,
    PreferenceEntryResponse,
    PreferencesSummaryResponse,
    PreferredCuisineItem,
    ProfileConstraintsSummary,
    SpicePreference,
    TypicalBudget,
    UpdatePreferencesRequest,
)
from app.services.availability_service import evaluate_availability
from app.services.profile_service import get_user_profile

FREQUENT_DISH_MIN_ORDERS = 2
FAVOURITE_RESTAURANT_MIN_ORDERS = 2
PREFERRED_CUISINE_MIN_ORDERS = 2
SPICE_INFERENCE_MIN_ORDERS = 2


def _normalize_cuisine_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        cleaned = " ".join(raw.strip().split())
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            out.append(cleaned)
    return out


def _completed_orders_with_context(
    db: Session,
    user_id: uuid.UUID,
    *,
    restaurant_id: str | None = None,
) -> list[tuple[Order, Restaurant, list[OrderItem], dict[str, Dish], datetime]]:
    """Fetch strictly user-scoped DELIVERED orders with joined restaurant, items, dishes, and completion time."""
    stmt = (
        select(Order)
        .where(Order.user_id == user_id, Order.status == OrderStatus.DELIVERED)
        .order_by(Order.updated_at.desc(), Order.created_at.desc())
    )
    if restaurant_id:
        stmt = stmt.where(Order.restaurant_id == restaurant_id)
    orders = db.scalars(stmt).all()
    if not orders:
        return []

    order_ids = [o.id for o in orders]
    rest_ids = {o.restaurant_id for o in orders}

    rests = {
        r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()
    }
    items_by_order: dict[uuid.UUID, list[OrderItem]] = defaultdict(list)
    dish_ids: set[str] = set()
    for oi in db.scalars(select(OrderItem).where(OrderItem.order_id.in_(order_ids))).all():
        items_by_order[oi.order_id].append(oi)
        dish_ids.add(oi.dish_id)

    dishes_map = (
        {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
        if dish_ids
        else {}
    )

    completed_at_map: dict[uuid.UUID, datetime] = {}
    for ev in db.scalars(
        select(OrderStatusEvent).where(
            OrderStatusEvent.order_id.in_(order_ids),
            OrderStatusEvent.to_status == OrderStatus.DELIVERED,
        )
    ).all():
        completed_at_map[ev.order_id] = ev.created_at

    out: list[tuple[Order, Restaurant, list[OrderItem], dict[str, Dish], datetime]] = []
    for o in orders:
        r = rests.get(o.restaurant_id)
        if r is None:
            continue
        ts = completed_at_map.get(o.id) or o.updated_at or o.created_at
        out.append((o, r, items_by_order.get(o.id, []), dishes_map, ts))
    return out


def _aggregate_from_orders(
    rows: list[tuple[Order, Restaurant, list[OrderItem], dict[str, Dish], datetime]],
) -> tuple[
    list[FrequentDishItem],
    list[FavouriteRestaurantItem],
    list[PreferredCuisineItem],
    SpicePreference,
    TypicalBudget | None,
]:
    dish_orders: dict[str, set[uuid.UUID]] = defaultdict(set)
    dish_qty: dict[str, int] = defaultdict(int)
    dish_last: dict[str, datetime] = {}
    dish_meta: dict[str, tuple[str, str, str]] = {}

    rest_count: dict[str, int] = defaultdict(int)
    rest_last: dict[str, datetime] = {}
    rest_meta: dict[str, tuple[str, str]] = {}

    cuisine_count: dict[str, int] = defaultdict(int)
    cuisine_last: dict[str, datetime] = {}

    spice_levels: list[int] = []
    spice_orders: set[uuid.UUID] = set()
    totals: list[int] = []

    for o, r, items, dishes_map, completed_at in rows:
        totals.append(int(o.grand_total_inr))

        rest_count[r.id] += 1
        rest_meta[r.id] = (r.name, r.cuisine)
        if r.id not in rest_last or completed_at > rest_last[r.id]:
            rest_last[r.id] = completed_at

        cuisine_count[r.cuisine] += 1
        if r.cuisine not in cuisine_last or completed_at > cuisine_last[r.cuisine]:
            cuisine_last[r.cuisine] = completed_at

        for oi in items:
            dish_orders[oi.dish_id].add(o.id)
            dish_qty[oi.dish_id] += int(oi.quantity)
            dish_meta[oi.dish_id] = (oi.dish_name_snapshot, r.id, r.name)
            if oi.dish_id not in dish_last or completed_at > dish_last[oi.dish_id]:
                dish_last[oi.dish_id] = completed_at
            d = dishes_map.get(oi.dish_id)
            if d is not None:
                spice_levels.append(int(d.spice_level))
                spice_orders.add(o.id)

    freq_dishes = [
        FrequentDishItem(
            dish_id=did,
            dish_name=dish_meta[did][0],
            restaurant_id=dish_meta[did][1],
            restaurant_name=dish_meta[did][2],
            order_count=len(oids),
            total_quantity=dish_qty[did],
            last_ordered_at=dish_last[did],
        )
        for did, oids in dish_orders.items()
        if len(oids) >= FREQUENT_DISH_MIN_ORDERS
    ]
    freq_dishes.sort(key=lambda x: (-x.order_count, -x.total_quantity, x.dish_id))

    fav_rests = [
        FavouriteRestaurantItem(
            restaurant_id=rid,
            restaurant_name=rest_meta[rid][0],
            cuisine=rest_meta[rid][1],
            completed_order_count=cnt,
            last_ordered_at=rest_last[rid],
            score=float(cnt),
        )
        for rid, cnt in rest_count.items()
        if cnt >= FAVOURITE_RESTAURANT_MIN_ORDERS
    ]
    fav_rests.sort(key=lambda x: (-x.completed_order_count, x.restaurant_id))

    pref_cuisines = [
        PreferredCuisineItem(
            cuisine=c,
            completed_order_count=cnt,
            last_ordered_at=cuisine_last[c],
        )
        for c, cnt in cuisine_count.items()
        if cnt >= PREFERRED_CUISINE_MIN_ORDERS
    ]
    pref_cuisines.sort(key=lambda x: (-x.completed_order_count, x.cuisine))

    if len(spice_orders) >= SPICE_INFERENCE_MIN_ORDERS and spice_levels:
        med_spice = float(statistics.median(spice_levels))
        spice_pref = SpicePreference(
            preferred_max_spice=min(5, max(0, round(med_spice))),
            preferred_level=round(med_spice, 2),
            source="inferred",
            evidence_count=len(spice_orders),
            confidence=round(min(1.0, len(spice_orders) / 5.0), 2),
        )
    else:
        spice_pref = SpicePreference()

    typical_budget: TypicalBudget | None = None
    if totals:
        typical_budget = TypicalBudget(
            average_order_total_inr=max(1, round(sum(totals) / len(totals))),
            median_order_total_inr=max(1, round(statistics.median(totals))),
            latest_order_total_inr=totals[0],
            completed_order_count=len(totals),
        )

    return freq_dishes, fav_rests, pref_cuisines, spice_pref, typical_budget


def _upsert_preference(
    db: Session,
    *,
    user_id: uuid.UUID,
    pref_key: str,
    pref_value: Any,
    source: str,
    confidence: float | None,
    evidence_count: int,
    last_observed_at: datetime | None,
    preserve_explicit: bool = False,
) -> UserPreference | None:
    existing = db.scalar(
        select(UserPreference).where(
            UserPreference.user_id == user_id,
            UserPreference.pref_key == pref_key,
        )
    )
    if existing is not None:
        if preserve_explicit and existing.source == "explicit":
            return existing
        existing.pref_value = pref_value
        existing.source = source
        existing.confidence = confidence
        existing.evidence_count = evidence_count
        existing.last_observed_at = last_observed_at
        existing.updated_at = datetime.now(UTC)
        return existing

    row = UserPreference(
        user_id=user_id,
        pref_key=pref_key,
        pref_value=pref_value,
        source=source,
        confidence=confidence,
        evidence_count=evidence_count,
        last_observed_at=last_observed_at,
    )
    db.add(row)
    return row


def refresh_inferred_preferences(db: Session, user_id: uuid.UUID) -> int:
    """Idempotently recompute inferred preference rows from DELIVERED orders only.

    Never overwrites rows where source == 'explicit'.
    """
    rows = _completed_orders_with_context(db, user_id)
    freq_dishes, fav_rests, pref_cuisines, spice_pref, typical_budget = _aggregate_from_orders(rows)
    now = datetime.now(UTC)
    count = len(rows)

    if freq_dishes:
        _upsert_preference(
            db,
            user_id=user_id,
            pref_key="frequently_ordered_items",
            pref_value=[d.model_dump(mode="json") for d in freq_dishes[:10]],
            source="inferred",
            confidence=round(min(1.0, count / 5.0), 2),
            evidence_count=count,
            last_observed_at=freq_dishes[0].last_ordered_at,
            preserve_explicit=True,
        )
    if fav_rests:
        _upsert_preference(
            db,
            user_id=user_id,
            pref_key="favourite_restaurants",
            pref_value=[r.model_dump(mode="json") for r in fav_rests[:10]],
            source="inferred",
            confidence=round(min(1.0, count / 5.0), 2),
            evidence_count=count,
            last_observed_at=fav_rests[0].last_ordered_at,
            preserve_explicit=True,
        )
    if pref_cuisines:
        _upsert_preference(
            db,
            user_id=user_id,
            pref_key="preferred_cuisines",
            pref_value=[c.model_dump(mode="json") for c in pref_cuisines[:10]],
            source="inferred",
            confidence=round(min(1.0, count / 5.0), 2),
            evidence_count=count,
            last_observed_at=pref_cuisines[0].last_ordered_at,
            preserve_explicit=True,
        )
    if spice_pref.source == "inferred":
        _upsert_preference(
            db,
            user_id=user_id,
            pref_key="preferred_spice_max",
            pref_value=spice_pref.preferred_max_spice,
            source="inferred",
            confidence=spice_pref.confidence,
            evidence_count=spice_pref.evidence_count,
            last_observed_at=now,
            preserve_explicit=True,
        )
    if typical_budget is not None:
        _upsert_preference(
            db,
            user_id=user_id,
            pref_key="typical_budget_inr",
            pref_value=typical_budget.model_dump(mode="json"),
            source="inferred",
            confidence=round(min(1.0, typical_budget.completed_order_count / 5.0), 2),
            evidence_count=typical_budget.completed_order_count,
            last_observed_at=rows[0][4] if rows else now,
            preserve_explicit=True,
        )
    db.commit()
    return count


def get_user_preferences_summary(db: Session, user: User) -> PreferencesSummaryResponse:
    """Return authoritative profile constraints + explicit & inferred preference memory."""
    prof = get_user_profile(db, user)
    order_rows = _completed_orders_with_context(db, user.id)
    freq_dishes, fav_rests, pref_cuisines, spice_pref, typical_budget = _aggregate_from_orders(order_rows)

    pref_rows = db.scalars(
        select(UserPreference)
        .where(UserPreference.user_id == user.id)
        .order_by(UserPreference.pref_key.asc())
    ).all()

    explicit_entries: list[PreferenceEntryResponse] = []
    inferred_entries: list[PreferenceEntryResponse] = []
    last_updated: datetime | None = None

    for pr in pref_rows:
        entry = PreferenceEntryResponse(
            pref_key=pr.pref_key,
            pref_value=pr.pref_value,
            source=pr.source,  # type: ignore[arg-type]
            confidence=pr.confidence,
            evidence_count=pr.evidence_count,
            last_observed_at=pr.last_observed_at,
            updated_at=pr.updated_at,
        )
        if last_updated is None or pr.updated_at > last_updated:
            last_updated = pr.updated_at
        if pr.source == "explicit":
            explicit_entries.append(entry)
            if pr.pref_key == "preferred_spice_max" and isinstance(pr.pref_value, int):
                spice_pref = SpicePreference(
                    preferred_max_spice=pr.pref_value,
                    preferred_level=float(pr.pref_value),
                    source="explicit",
                    evidence_count=max(1, pr.evidence_count),
                    confidence=1.0,
                )
        else:
            inferred_entries.append(entry)

    return PreferencesSummaryResponse(
        frequently_ordered_items=freq_dishes,
        favourite_restaurants=fav_rests,
        preferred_cuisines=pref_cuisines,
        spice_preference=spice_pref,
        typical_budget=typical_budget,
        explicit_preferences=explicit_entries,
        inferred_preferences=inferred_entries,
        profile_constraints=ProfileConstraintsSummary(
            diet=prof.diet.value,
            allergens=list(prof.allergens),
            city=prof.city,
            budget_inr=prof.budget_inr,
        ),
        completed_order_count=len(order_rows),
        last_updated_at=last_updated,
    )


def update_explicit_preferences(
    db: Session,
    user: User,
    payload: UpdatePreferencesRequest,
) -> PreferencesSummaryResponse:
    """Persist explicit user preference corrections (never modifies diet/allergen safety rules)."""
    now = datetime.now(UTC)
    if payload.preferred_spice_max is not None:
        _upsert_preference(
            db,
            user_id=user.id,
            pref_key="preferred_spice_max",
            pref_value=int(payload.preferred_spice_max),
            source="explicit",
            confidence=1.0,
            evidence_count=1,
            last_observed_at=now,
            preserve_explicit=False,
        )
    if payload.preferred_cuisines is not None:
        _upsert_preference(
            db,
            user_id=user.id,
            pref_key="preferred_cuisines",
            pref_value=_normalize_cuisine_list(payload.preferred_cuisines),
            source="explicit",
            confidence=1.0,
            evidence_count=1,
            last_observed_at=now,
            preserve_explicit=False,
        )
    if payload.disliked_cuisines is not None:
        _upsert_preference(
            db,
            user_id=user.id,
            pref_key="disliked_cuisines",
            pref_value=_normalize_cuisine_list(payload.disliked_cuisines),
            source="explicit",
            confidence=1.0,
            evidence_count=1,
            last_observed_at=now,
            preserve_explicit=False,
        )
    db.commit()
    return get_user_preferences_summary(db, user)


def clear_user_preferences(db: Session, user: User) -> int:
    """Clear all preference memory rows for the user WITHOUT deleting completed orders."""
    res = db.execute(delete(UserPreference).where(UserPreference.user_id == user.id))
    db.commit()
    return int(res.rowcount or 0)


def get_completed_order_history(
    db: Session,
    user: User,
    *,
    restaurant_id: str | None = None,
    limit: int = 20,
) -> list[HistoricalOrderSummary]:
    rows = _completed_orders_with_context(db, user.id, restaurant_id=restaurant_id)
    out: list[HistoricalOrderSummary] = []
    for o, r, items, _, completed_at in rows[: max(1, min(limit, 50))]:
        out.append(
            HistoricalOrderSummary(
                order_id=o.id,
                restaurant_id=r.id,
                restaurant_name=r.name,
                cuisine=r.cuisine,
                status=o.status,
                grand_total_inr=o.grand_total_inr,
                completed_at=completed_at,
                items_count=sum(int(i.quantity) for i in items),
            )
        )
    return out


def get_completed_order_detail(db: Session, user: User, order_id: uuid.UUID) -> HistoricalOrderDetail:
    rows = _completed_orders_with_context(db, user.id)
    for o, r, items, _, completed_at in rows:
        if o.id == order_id:
            return HistoricalOrderDetail(
                order_id=o.id,
                restaurant_id=r.id,
                restaurant_name=r.name,
                cuisine=r.cuisine,
                status=o.status,
                grand_total_inr=o.grand_total_inr,
                completed_at=completed_at,
                items_count=sum(int(i.quantity) for i in items),
                subtotal_inr=o.subtotal_inr,
                delivery_fee_inr=o.delivery_fee_inr,
                tax_inr=o.tax_inr,
                delivery_city=o.delivery_city,
                items=[
                    HistoricalOrderItemSummary(
                        dish_id=oi.dish_id,
                        dish_name_snapshot=oi.dish_name_snapshot,
                        veg_type_snapshot=oi.veg_type_snapshot,
                        jain_friendly_snapshot=oi.jain_friendly_snapshot,
                        allergens_snapshot=list(oi.allergens_snapshot),
                        unit_price_inr=oi.unit_price_inr,
                        quantity=oi.quantity,
                        line_total_inr=oi.line_total_inr,
                    )
                    for oi in items
                ],
            )
    raise AppError("ORDER_NOT_FOUND", "Completed order not found.", status_code=404)


def get_most_recent_completed_order(
    db: Session,
    user: User,
    *,
    restaurant_id: str | None = None,
) -> tuple[Order, Restaurant, list[OrderItem], dict[str, Dish], datetime] | None:
    rows = _completed_orders_with_context(db, user.id, restaurant_id=restaurant_id)
    return rows[0] if rows else None


def get_favorites_summary(db: Session, user: User) -> FavoritesHistoryResponse:
    rows = _completed_orders_with_context(db, user.id)
    freq_dishes, fav_rests, pref_cuisines, _, _ = _aggregate_from_orders(rows)
    return FavoritesHistoryResponse(
        frequently_ordered_items=freq_dishes,
        favourite_restaurants=fav_rests,
        preferred_cuisines=pref_cuisines,
        completed_order_count=len(rows),
    )


def revalidate_historical_order_items(
    db: Session,
    user: User,
    row: tuple[Order, Restaurant, list[OrderItem], dict[str, Dish], datetime],
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]]]:
    """Revalidate a historical completed order against CURRENT availability & profile safety rules.

    Returns (restaurant_orderable, eligible_dishes, blocked_or_unavailable_dishes).
    """
    _, rest, items, dishes_map, _ = row
    settings = get_settings()
    avail = evaluate_availability(
        is_open_flag=bool(rest.is_open),
        open_hours=rest.open_hours,
        clock_enforced=settings.enforce_open_hours_clock,
    )
    prof = get_user_profile(db, user)

    eligible: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for oi in items:
        dish = dishes_map.get(oi.dish_id)
        if dish is None:
            blocked.append(
                {
                    "id": oi.dish_id,
                    "name": oi.dish_name_snapshot,
                    "reason": "no longer on the menu",
                }
            )
            continue
        safety = evaluate_dish_safety(
            dish_name=dish.name,
            veg_type=dish.veg_type,
            jain_friendly=bool(dish.jain_friendly),
            dish_allergens=list(dish.allergens or []),
            profile_diet=prof.diet,
            excluded_allergens=list(prof.allergens),
        )
        if safety.safety_status != "safe":
            blocked.append(
                {
                    "id": dish.id,
                    "name": dish.name,
                    "reason": ", ".join(safety.safety_reasons) or f"safety status: {safety.safety_status}",
                }
            )
            continue
        eligible.append(
            {
                "id": dish.id,
                "name": dish.name,
                "price_inr": int(dish.price_inr),
                "spice_level": int(dish.spice_level),
                "quantity": int(oi.quantity),
                "safety_status": safety.safety_status,
            }
        )
    return bool(avail.is_orderable), eligible, blocked
