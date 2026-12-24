"""Time-of-day-aware contextual food recommendation service (Stage 17).

Default local meal windows (Asia/Kolkata, injectable clock for deterministic tests):
- breakfast:      06:00 - 10:59
- lunch:          11:00 - 15:29
- evening_snacks: 15:30 - 18:29
- dinner:         18:30 - 22:29
- late_night:     22:30 - 05:59

Safety invariant:
- Only REAL dataset dishes from orderable restaurants are recommended.
- Current profile dietary, Jain, and conservative allergen safety rules ALWAYS win
  over meal-period relevance, ratings, or preference memory.
- Empty allergen metadata is never treated as verified allergen-free.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Dish, Restaurant, User
from app.policy.safety import evaluate_dish_safety
from app.services import preference_service
from app.services.availability_service import evaluate_availability
from app.services.profile_service import get_user_profile

MealPeriod = Literal["breakfast", "lunch", "evening_snacks", "dinner", "late_night"]

DEFAULT_TIMEZONE = "Asia/Kolkata"

MEAL_PERIOD_KEYWORDS: dict[MealPeriod, tuple[str, ...]] = {
    "breakfast": ("dosa", "idli", "poha", "upma", "sandwich", "paratha", "vada", "uttapam", "pongal"),
    "lunch": ("thali", "rice", "biryani", "roti", "curry", "dal", "pulao", "khichdi"),
    "evening_snacks": ("samosa", "vada pav", "sandwich", "chaat", "snack", "bhel", "pakora", "tikki", "chai", "cutlet"),
    "dinner": ("paneer", "biryani", "roti", "curry", "naan", "rice", "dal", "tikka", "masala"),
    "late_night": ("sandwich", "rice", "dosa", "idli", "upma", "soup", "noodles", "khichdi", "roll", "pulao"),
}

MEAL_PERIOD_LABELS: dict[MealPeriod, dict[str, str]] = {
    "breakfast": {"en": "breakfast", "hinglish": "breakfast (subah ka nashta)", "hi": "नाश्ता (breakfast)"},
    "lunch": {"en": "lunch", "hinglish": "lunch", "hi": "लंच"},
    "evening_snacks": {"en": "evening snacks", "hinglish": "shaam ke snacks", "hi": "शाम का नाश्ता"},
    "dinner": {"en": "dinner", "hinglish": "dinner", "hi": "डिनर"},
    "late_night": {"en": "late night", "hinglish": "late night", "hi": "देर रात का हल्का खाना"},
}


@dataclass(frozen=True)
class TimeRecommendationResult:
    meal_period: MealPeriod
    timezone: str
    local_time_iso: str
    candidates: list[dict[str, Any]]


def determine_meal_period(
    now: datetime | None = None,
    *,
    tz_name: str = DEFAULT_TIMEZONE,
) -> tuple[MealPeriod, datetime]:
    """Deterministically map a timestamp to one of the 5 meal periods in the target timezone."""
    tz = ZoneInfo(tz_name)
    base = now if now is not None else datetime.now(UTC)
    if base.tzinfo is None or base.utcoffset() is None:
        base = base.replace(tzinfo=UTC)
    local_dt = base.astimezone(tz)
    minutes = local_dt.hour * 60 + local_dt.minute

    if 6 * 60 <= minutes <= 10 * 60 + 59:
        period: MealPeriod = "breakfast"
    elif 11 * 60 <= minutes <= 15 * 60 + 29:
        period = "lunch"
    elif 15 * 60 + 30 <= minutes <= 18 * 60 + 29:
        period = "evening_snacks"
    elif 18 * 60 + 30 <= minutes <= 22 * 60 + 29:
        period = "dinner"
    else:
        period = "late_night"
    return period, local_dt


def recommend_for_time_of_day(
    db: Session,
    user: User,
    *,
    clock: Callable[[], datetime] | None = None,
    now: datetime | None = None,
    tz_name: str = DEFAULT_TIMEZONE,
    requested_period: MealPeriod | None = None,
    max_price_inr: int | None = None,
    limit: int = 5,
) -> TimeRecommendationResult:
    """Recommend real, safe, available dishes ranked by meal period, preference memory, and rating."""
    settings = get_settings()
    ts = now if now is not None else (clock() if clock is not None else datetime.now(UTC))
    detected_period, local_dt = determine_meal_period(ts, tz_name=tz_name)
    period: MealPeriod = requested_period or detected_period
    keywords = MEAL_PERIOD_KEYWORDS[period]

    prof = get_user_profile(db, user)
    prefs = preference_service.get_user_preferences_summary(db, user)
    fav_rest_ids = {r.restaurant_id for r in prefs.favourite_restaurants}
    pref_cuisines = {c.cuisine.lower() for c in prefs.preferred_cuisines}
    spice_max = prefs.spice_preference.preferred_max_spice

    rests = db.scalars(
        select(Restaurant).where(Restaurant.city == prof.city).order_by(Restaurant.id.asc())
    ).all()
    orderable_rests = {
        r.id: r
        for r in rests
        if evaluate_availability(
            is_open_flag=bool(r.is_open),
            open_hours=r.open_hours,
            clock_enforced=settings.enforce_open_hours_clock,
            at_time=local_dt,
        ).is_orderable
    }
    if not orderable_rests:
        return TimeRecommendationResult(
            meal_period=period,
            timezone=tz_name,
            local_time_iso=local_dt.isoformat(),
            candidates=[],
        )

    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id.in_(orderable_rests.keys())).order_by(Dish.id.asc())
    ).all()

    scored: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for d in dishes:
        if max_price_inr is not None and int(d.price_inr) > max_price_inr:
            continue
        if prof.budget_inr is not None and max_price_inr is None and int(d.price_inr) > prof.budget_inr:
            continue
        safety = evaluate_dish_safety(
            dish_name=d.name,
            veg_type=d.veg_type,
            jain_friendly=bool(d.jain_friendly),
            dish_allergens=list(d.allergens or []),
            profile_diet=prof.diet,
            excluded_allergens=list(prof.allergens),
        )
        # Hard safety gate: never recommend blocked or uncertain-allergen dishes
        if safety.safety_status != "safe":
            continue

        rest = orderable_rests[d.restaurant_id]
        name_low = d.name.lower()
        meal_match = 1 if any(kw in name_low for kw in keywords) else 0
        # For late_night, prefer lighter/faster dishes when scores tie
        is_fav_rest = 1 if rest.id in fav_rest_ids else 0
        is_pref_cuisine = 1 if rest.cuisine.lower() in pref_cuisines else 0
        spice_ok = 1 if (spice_max is None or int(d.spice_level) <= spice_max) else 0

        score_key = (
            -meal_match,
            -is_fav_rest,
            -is_pref_cuisine,
            -spice_ok,
            -float(rest.rating),
            -float(d.rating),
            int(d.prep_minutes),
            d.id,
        )
        scored.append(
            (
                score_key,
                {
                    "id": d.id,
                    "name": d.name,
                    "restaurant_id": rest.id,
                    "restaurant_name": rest.name,
                    "cuisine": rest.cuisine,
                    "price_inr": int(d.price_inr),
                    "spice_level": int(d.spice_level),
                    "prep_minutes": int(d.prep_minutes),
                    "rating": float(d.rating),
                    "restaurant_rating": float(rest.rating),
                    "meal_match": bool(meal_match),
                    "safety_status": safety.safety_status,
                },
            )
        )

    scored.sort(key=lambda pair: pair[0])
    return TimeRecommendationResult(
        meal_period=period,
        timezone=tz_name,
        local_time_iso=local_dt.isoformat(),
        candidates=[item for _, item in scored[: max(1, min(limit, 10))]],
    )
