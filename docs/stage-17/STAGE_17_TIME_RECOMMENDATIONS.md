# Stage 17 — Time-of-Day-Aware Food Recommendations

## Overview

`backend/app/services/time_recommendation_service.py` provides deterministic, safety-first dish recommendations tailored to the current local meal period (default timezone: `Asia/Kolkata`, injectable clock/timestamp for reproducible testing).

## Meal Period Windows (`Asia/Kolkata`)

| Meal Period | Start | End | Label (EN) |
| --- | --- | --- | --- |
| `breakfast` | `06:00` | `10:59` | breakfast |
| `lunch` | `11:00` | `15:29` | lunch |
| `evening_snacks` | `15:30` | `18:29` | evening snacks |
| `dinner` | `18:30` | `22:29` | dinner |
| `late_night` | `22:30` | `05:59` | late night |

`determine_meal_period(now=None, tz_name="Asia/Kolkata")` returns `(MealPeriod, local_dt)`.

## Recommendation Pipeline

`recommend_for_time_of_day(db, user, *, clock=None, now=None, tz_name="Asia/Kolkata", requested_period=None, max_price_inr=None, limit=5)`:

1. Resolves the meal period using `requested_period` (when explicitly requested, e.g., `"suggest breakfast"`) or `determine_meal_period()` with the injected `clock`/`now`.
2. Loads the user's current profile (`diet`, `allergens`, `city`, `budget_inr`) and preference summary from Stage 15 (`preference_service.get_user_preferences_summary()`).
3. Filters restaurants strictly by `evaluate_availability()` — explicitly closed or non-orderable restaurants are excluded.
4. Filters dishes strictly by `is_available`, optional `max_price_inr` cap, and `evaluate_dish_safety()`.
   - **Hard safety gate:** Only dishes with `safety.safety_status == "safe"` are eligible (Jain, vegetarian, eggetarian, and allergen exclusions are strictly enforced).
5. Ranks eligible dishes deterministically by:
   1. Meal-period keyword match
   2. User's favorite/previously ordered restaurant
   3. Preferred cuisine match
   4. Spice preference compatibility
   5. Restaurant rating (descending)
   6. Dish rating (descending)
   7. Preparation time (ascending)
   8. Dish ID (`d.id`, ascending tie-breaker)
6. Returns `TimeRecommendationResult` containing `meal_period`, `timezone`, `local_time_iso`, and top `candidates`.

## Explicit Request Precedence

If the user names a specific dish (e.g., `"Order biryani for breakfast"`), a dish ID (`Dxxxx`), or a specific restaurant (`"from Tiffin Express"`), `extract_intent()` routes to `dish_search` instead of `time_recommendation`.

## Zero Auto-Add Guarantee

`node_time_recommendation` stores eligible recommendations in `menu_candidates` and presents numbered options (`select 1` or `Add <Dxxxx>`). It **never** calls `add_to_cart` automatically.
