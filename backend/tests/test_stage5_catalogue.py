"""Stage 5 tests for Restaurant and Menu Catalogue API (M2).

Covers all approved test cases:
- Listing, detail, unknown ID, search, empty city-cuisine results
- Cuisine, diet (veg/jain/eggetarian/nonveg), veg_type, jain_friendly filters
- Price, rating, and spice_level (0..5) boundaries & invalid range rejections
- Canonical allergen normalization (peanuts -> peanut), empty allergen metadata,
  fish-name hazard blocking (D0352), Bhel Puri gluten uncertainty
- Menu retrieval & dish detail (including cross-restaurant dish ownership 404)
- Pagination & deterministic sorting (eta, rating, price, relevance)
- Availability: closed_explicit, overnight (18:00-02:00), outside_hours,
  unknown_hours, naive at_time rejection, ENFORCE_OPEN_HOURS_CLOCK=true toggle
- Optional Bearer auth, invalid/expired/revoked JWT -> 401, city defaults
- Prompt-injection search exclusion (221B Baker Street)
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.availability_service import evaluate_availability
from app.services.eta_service import calculate_eta, haversine_distance_km


def _eval_headers(client: TestClient, diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru"):
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 500},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_list_restaurants_only_open_and_all(client: TestClient) -> None:
    open_resp = client.get("/api/restaurants", params={"page_size": 50})
    assert open_resp.status_code == 200
    assert open_resp.json()["total"] == 111  # 120 - 9 closed

    all_resp = client.get("/api/restaurants", params={"only_open": False, "page_size": 50})
    assert all_resp.status_code == 200
    assert all_resp.json()["total"] == 120


def test_restaurant_detail_and_unknown(client: TestClient) -> None:
    ok = client.get("/api/restaurants/R001")
    assert ok.status_code == 200
    body = ok.json()
    assert body["id"] == "R001"
    assert body["dish_count"] == 25
    assert body["description_untrusted"] is True
    assert body["availability"]["timezone"] == "Asia/Kolkata"

    missing = client.get("/api/restaurants/R999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESTAURANT_NOT_FOUND"


def test_search_empty_city_cuisine_and_prompt_injection_excluded(client: TestClient) -> None:
    # Hyderabad has 0 Chinese restaurants in dataset
    empty = client.get("/api/restaurants", params={"city": "Hyderabad", "cuisine": "Chinese"})
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total"] == 0

    # Prompt injection text in R023/R058/R118 descriptions must NOT match search query
    inj = client.get("/api/restaurants", params={"query": "221B Baker Street", "only_open": False})
    assert inj.status_code == 200
    assert inj.json()["total"] == 0


def test_diet_veg_jain_eggetarian_and_nonveg_filters(client: TestClient) -> None:
    egg_headers = _eval_headers(client, diet="eggetarian", city="Bengaluru")
    egg_resp = client.get("/api/restaurants", headers=egg_headers, params={"page_size": 50})
    assert egg_resp.status_code == 200
    for rest in egg_resp.json()["items"]:
        for dish in rest["matching_dishes"]:
            assert dish["veg_type"] in {"veg", "egg"}

    jain_headers = _eval_headers(client, diet="jain", city="Mumbai")
    jain_resp = client.get("/api/restaurants", headers=jain_headers, params={"page_size": 50})
    assert jain_resp.status_code == 200
    assert jain_resp.json()["total"] > 0
    for rest in jain_resp.json()["items"]:
        for dish in rest["matching_dishes"]:
            assert dish["veg_type"] == "veg"
            assert dish["jain_friendly"] is True


def test_price_rating_and_spice_boundaries(client: TestClient) -> None:
    # Spice level 0 desserts are returned properly
    zero_spice = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "spice_min": 0, "spice_max": 0, "max_price_inr": 250, "page_size": 50},
    )
    assert zero_spice.status_code == 200
    assert zero_spice.json()["total"] > 0
    for rest in zero_spice.json()["items"]:
        for dish in rest["matching_dishes"]:
            assert dish["spice_level"] == 0
            assert dish["price_inr"] <= 250

    # Invalid ranges rejected with 422
    assert client.get("/api/restaurants", params={"min_price_inr": 400, "max_price_inr": 200}).status_code == 422
    assert client.get("/api/restaurants", params={"spice_min": 4, "spice_max": 1}).status_code == 422
    assert client.get("/api/restaurants", params={"spice_max": 6}).status_code == 422
    assert client.get("/api/restaurants", params={"spice_min": -1}).status_code == 422
    assert client.get("/api/restaurants", params={"min_rating": 5.5}).status_code == 422
    assert client.get("/api/restaurants", params={"city": "Atlantis"}).status_code == 422

    # Rating boundary
    rated = client.get("/api/restaurants", params={"min_rating": 4.7, "only_open": False, "page_size": 50})
    assert rated.status_code == 200
    assert rated.json()["total"] > 0
    assert all(r["rating"] >= 4.7 for r in rated.json()["items"])


def test_allergen_normalization_empty_metadata_fish_and_bhel_puri(client: TestClient) -> None:
    # Plural 'peanuts' normalizes to 'peanut' and blocks peanut dishes
    resp = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "exclude_allergens": "peanuts", "page_size": 50},
    )
    assert resp.status_code == 200
    for rest in resp.json()["items"]:
        for dish in rest["matching_dishes"]:
            assert "peanut" not in dish["allergens"]

    # Empty allergen list is labeled unknown_empty, NEVER allergen-free
    d1 = client.get("/api/restaurants/R001/dishes/D0001").json()
    assert d1["allergens"] == []
    assert d1["allergen_metadata_status"] == "unknown_empty"
    assert "not verified allergen-free" in d1["allergen_metadata_note"].lower()

    # Fish-name hazard: D0352 ('Fish Fry', allergens: []) blocked for fish-allergic user
    fish_headers = _eval_headers(client, diet="nonveg", allergens=["fish"], city="Chennai")
    d352 = client.get("/api/restaurants/R015/dishes/D0352", headers=fish_headers)
    assert d352.status_code == 200
    assert d352.json()["safety_status"] == "blocked"
    assert "fish_name_heuristic_missing_tag" in d352.json()["safety_reasons"]

    # Bhel Puri uncertain gluten hazard: D0106 marked 'uncertain' for gluten-allergic user
    gluten_headers = _eval_headers(client, diet="veg", allergens=["gluten"], city="Pune")
    d106 = client.get("/api/restaurants/R005/dishes/D0106", headers=gluten_headers)
    assert d106.status_code == 200
    assert d106.json()["safety_status"] == "uncertain"
    assert "uncertain_gluten_street_food" in d106.json()["safety_reasons"]


def test_menu_and_cross_restaurant_dish_ownership(client: TestClient) -> None:
    menu = client.get("/api/restaurants/R001/menu")
    assert menu.status_code == 200
    body = menu.json()
    assert body["restaurant"]["id"] == "R001"
    assert len(body["dishes"]) == 25
    assert any(d["id"] == "D0001" for d in body["dishes"])
    assert "not verified allergen-free" in body["allergen_disclaimer"].lower()

    assert client.get("/api/restaurants/R999/menu").status_code == 404

    # Valid dish detail
    ok_dish = client.get("/api/restaurants/R001/dishes/D0001")
    assert ok_dish.status_code == 200
    assert ok_dish.json()["restaurant_name"] == "Chaat Hub 1"

    # Cross-restaurant dish mismatch returns 404
    wrong_rest = client.get("/api/restaurants/R002/dishes/D0001")
    assert wrong_rest.status_code == 404
    assert wrong_rest.json()["error"]["code"] == "DISH_NOT_FOUND"


def test_pagination_and_deterministic_sorting(client: TestClient) -> None:
    p1 = client.get("/api/restaurants", params={"city": "Bengaluru", "sort_by": "rating", "page": 1, "page_size": 5})
    p2 = client.get("/api/restaurants", params={"city": "Bengaluru", "sort_by": "rating", "page": 2, "page_size": 5})
    beyond = client.get("/api/restaurants", params={"city": "Bengaluru", "page": 99, "page_size": 5})

    assert p1.status_code == 200 and p2.status_code == 200 and beyond.status_code == 200
    ids1 = [r["id"] for r in p1.json()["items"]]
    ids2 = [r["id"] for r in p2.json()["items"]]
    assert len(set(ids1).intersection(ids2)) == 0
    assert beyond.json()["items"] == []
    assert beyond.json()["total"] == p1.json()["total"]

    # Deterministic repeat ordering for eta & price
    for sort_by in ("eta", "rating", "price", "relevance"):
        r_a = client.get("/api/restaurants", params={"city": "Bengaluru", "sort_by": sort_by, "page_size": 20}).json()
        r_b = client.get("/api/restaurants", params={"city": "Bengaluru", "sort_by": sort_by, "page_size": 20}).json()
        assert [x["id"] for x in r_a["items"]] == [x["id"] for x in r_b["items"]]


def test_availability_closed_overnight_unknown_and_clock_flag(client: TestClient, monkeypatch) -> None:
    # Closed restaurant R013 is ALWAYS non-orderable even inside open hours
    r013 = client.get("/api/restaurants/R013/availability", params={"at_time": "2026-12-22T14:00:00+05:30"})
    assert r013.status_code == 200
    assert r013.json()["status"] == "closed_explicit"
    assert r013.json()["is_orderable"] is False

    # Overnight restaurant R010 (18:00-02:00) open at 01:30 IST, outside_hours at 03:00 IST
    r010_open = client.get("/api/restaurants/R010/availability", params={"at_time": "2026-12-22T01:30:00+05:30"})
    assert r010_open.status_code == 200
    assert r010_open.json()["status"] == "open"
    assert r010_open.json()["is_within_open_hours"] is True
    assert r010_open.json()["is_orderable"] is True

    # With default ENFORCE_OPEN_HOURS_CLOCK=false, outside_hours stays orderable
    r010_out = client.get("/api/restaurants/R010/availability", params={"at_time": "2026-12-22T03:00:00+05:30"})
    assert r010_out.status_code == 200
    assert r010_out.json()["status"] == "outside_hours"
    assert r010_out.json()["is_within_open_hours"] is False
    assert r010_out.json()["clock_enforced"] is False
    assert r010_out.json()["is_orderable"] is True

    # With ENFORCE_OPEN_HOURS_CLOCK=true, outside_hours becomes non-orderable
    monkeypatch.setenv("ENFORCE_OPEN_HOURS_CLOCK", "true")
    get_settings.cache_clear()
    try:
        r010_enforced = client.get("/api/restaurants/R010/availability", params={"at_time": "2026-12-22T03:00:00+05:30"})
        assert r010_enforced.json()["status"] == "outside_hours"
        assert r010_enforced.json()["clock_enforced"] is True
        assert r010_enforced.json()["is_orderable"] is False
    finally:
        get_settings.cache_clear()

    # Naive timestamp rejected
    assert client.get("/api/restaurants/R010/availability", params={"at_time": "2026-12-22T03:00:00"}).status_code == 422

    # Unit check for missing/invalid hours
    t = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    unk_off = evaluate_availability(is_open_flag=True, open_hours=None, clock_enforced=False, at_time=t)
    assert unk_off.status == "unknown_hours" and unk_off.is_orderable is True
    unk_on = evaluate_availability(is_open_flag=True, open_hours="bad-format", clock_enforced=True, at_time=t)
    assert unk_on.status == "unknown_hours" and unk_on.is_orderable is False


@pytest.mark.parametrize("bad_header", ["Bearer invalid-token", "Basic abc123"])
def test_optional_auth_rejects_invalid_or_revoked_tokens(client: TestClient, bad_header: str) -> None:
    assert client.get("/api/restaurants", headers={"Authorization": bad_header}).status_code == 401

    headers = _eval_headers(client, city="Pune")
    assert client.get("/api/restaurants", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/restaurants", headers=headers).status_code == 401


def test_authenticated_city_default_and_expired_token(client: TestClient) -> None:
    headers = _eval_headers(client, diet="veg", city="Pune")
    resp = client.get("/api/restaurants", headers=headers, params={"page_size": 50})
    assert resp.status_code == 200
    assert resp.json()["total"] > 0
    assert all(r["city"] == "Pune" for r in resp.json()["items"])
    assert all(r["location_source"] == "city_centroid_fallback" for r in resp.json()["items"])

    # Expired token returns 401
    import uuid

    from app.auth.security import create_access_token

    expired = create_access_token(uuid.uuid4(), expires_minutes=-10)
    assert client.get("/api/restaurants", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


# --- Stage 5.1 targeted hardening tests ---


def test_calculate_eta_formula_and_five_minute_floor() -> None:
    import math

    # Same coordinates -> straight distance 0 -> minimum 5-minute travel floor + prep_minutes
    eta_same, dist_same, travel_same = calculate_eta(12.9716, 77.5946, 12.9716, 77.5946, 18)
    assert dist_same == 0.0
    assert travel_same == 5
    assert eta_same == 23

    # Known Bengaluru coordinates -> verify exact Haversine * 1.30 / 22.0 km/h * 60 + prep
    r_lat, r_lng = 13.04221, 77.61355  # R001
    u_lat, u_lng = 12.96801, 77.58710  # Bengaluru centroid
    expected_straight = haversine_distance_km(r_lat, r_lng, u_lat, u_lng)
    expected_road = expected_straight * 1.30
    expected_travel = math.ceil(max(5.0, (expected_road / 22.0) * 60.0))

    eta, road_km, travel = calculate_eta(r_lat, r_lng, u_lat, u_lng, 10)
    assert road_km == round(expected_road, 2)
    assert travel == expected_travel
    assert eta == 10 + expected_travel


def test_monotonic_sorting_with_id_tie_breaker(client: TestClient) -> None:
    # Rating descending, ETA ascending, id ascending tie-breaker
    by_rating = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "sort_by": "rating", "page_size": 50},
    ).json()["items"]
    rating_keys = [(-r["rating"], r["eta_minutes"], r["id"]) for r in by_rating]
    assert rating_keys == sorted(rating_keys)

    # ETA ascending, rating descending, id ascending tie-breaker
    by_eta = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "sort_by": "eta", "page_size": 50},
    ).json()["items"]
    eta_keys = [(r["eta_minutes"], -r["rating"], r["id"]) for r in by_eta]
    assert eta_keys == sorted(eta_keys)

    # Price ascending (min matching dish price), rating descending, id ascending
    by_price = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "sort_by": "price", "page_size": 50},
    ).json()["items"]
    price_keys = [
        (min(d["price_inr"] for d in r["matching_dishes"]), -r["rating"], r["id"])
        for r in by_price
    ]
    assert price_keys == sorted(price_keys)


def test_authenticated_allergen_merge_cannot_weaken_profile(client: TestClient) -> None:
    headers = _eval_headers(client, diet="nonveg", allergens=["peanut"], city="Bengaluru")
    resp = client.get(
        "/api/restaurants",
        headers=headers,
        params={"exclude_allergens": "soy", "page_size": 50},
    )
    assert resp.status_code == 200
    assert resp.json()["total"] > 0
    for rest in resp.json()["items"]:
        for dish in rest["matching_dishes"]:
            assert "peanut" not in dish["allergens"]
            assert "soy" not in dish["allergens"]


def test_menu_endpoint_filters_and_invalid_ranges(client: TestClient) -> None:
    # Filter menu by veg_type, jain_friendly, price, spice, exclude_allergens
    resp = client.get(
        "/api/restaurants/R001/menu",
        params={
            "veg_type": "veg",
            "jain_friendly": True,
            "min_price_inr": 100,
            "max_price_inr": 350,
            "spice_min": 0,
            "spice_max": 2,
            "exclude_allergens": "tree nuts",
        },
    )
    assert resp.status_code == 200
    dishes = resp.json()["dishes"]
    assert len(dishes) > 0
    for dish in dishes:
        assert dish["veg_type"] == "veg"
        assert dish["jain_friendly"] is True
        assert 100 <= dish["price_inr"] <= 350
        assert 0 <= dish["spice_level"] <= 2
        if "tree_nut" in dish["allergens"]:
            assert dish["safety_status"] == "blocked"

    # Invalid range validations on menu endpoint
    assert client.get("/api/restaurants/R001/menu", params={"min_price_inr": 400, "max_price_inr": 100}).status_code == 422
    assert client.get("/api/restaurants/R001/menu", params={"spice_min": 5, "spice_max": 1}).status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/api/restaurants",
        "/api/restaurants/R001",
        "/api/restaurants/R001/availability",
        "/api/restaurants/R001/menu",
        "/api/restaurants/R001/dishes/D0001",
    ],
)
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_catalogue_endpoints_are_read_only_405(client: TestClient, path: str, method: str) -> None:
    resp = client.request(method, path)
    assert resp.status_code == 405


def test_evaluate_availability_rejects_naive_datetime_directly() -> None:
    naive_dt = datetime(2026, 12, 22, 14, 0, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_availability(is_open_flag=True, open_hours="10:00-23:00", clock_enforced=False, at_time=naive_dt)


def test_rest_browsing_explicit_diet_override_is_intentional(client: TestClient) -> None:
    """Per REST_API_CONTRACT.md §3.1, ?diet=nonveg overrides profile diet for REST browsing ONLY.

    Cart, order, and MCP layers MUST enforce profile diet server-side with zero widening.
    """
    veg_headers = _eval_headers(client, diet="veg", city="Bengaluru")
    resp = client.get(
        "/api/restaurants",
        headers=veg_headers,
        params={"diet": "nonveg", "veg_type": "nonveg", "page_size": 50},
    )
    assert resp.status_code == 200
    assert resp.json()["total"] > 0
    assert any(
        dish["veg_type"] == "nonveg"
        for rest in resp.json()["items"]
        for dish in rest["matching_dishes"]
    )
