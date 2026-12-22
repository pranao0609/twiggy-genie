"""Stage 6.1 tests: Restaurant Discovery, ETA validation, and budget awareness."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import CITY_CENTROIDS
from app.db.models import Dish, Restaurant
from app.services.eta_service import calculate_eta, haversine_distance_km


def _eval_headers(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 500,
) -> dict[str, str]:
    payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_complete_eta_filtering_uses_prep_plus_travel(client: TestClient, db_session: Session) -> None:
    # Find an open Bengaluru restaurant with a dish where prep <= max_eta < prep + travel
    u_lat, u_lng = CITY_CENTROIDS["Bengaluru"]
    open_blr = db_session.scalars(
        select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)).order_by(Restaurant.id)
    ).all()
    target_rest = None
    target_prep = None
    target_eta = None
    for rest in open_blr:
        dishes = db_session.scalars(select(Dish).where(Dish.restaurant_id == rest.id)).all()
        for d in dishes:
            eta, _, travel = calculate_eta(rest.lat, rest.lng, u_lat, u_lng, int(d.prep_minutes))
            if travel >= 6:
                target_rest = rest
                target_prep = int(d.prep_minutes)
                target_eta = eta
                break
        if target_rest is not None:
            break

    assert target_rest is not None and target_prep is not None and target_eta is not None
    # max_eta is >= prep_minutes, but strictly < complete ETA (prep + travel)
    cutoff = target_eta - 1
    assert cutoff >= target_prep

    headers = _eval_headers(client, diet="nonveg", city="Bengaluru", budget=5000)
    resp = client.get("/api/restaurants", headers=headers, params={"max_eta_minutes": cutoff, "page_size": 50})
    assert resp.status_code == 200
    for rest in resp.json()["items"]:
        for dish in rest["matching_dishes"]:
            assert dish["eta_minutes"] <= cutoff


def test_user_coordinates_eta_vs_city_centroid_fallback(client: TestClient, db_session: Session) -> None:
    r001 = db_session.get(Restaurant, "R001")
    assert r001 is not None

    # 1. Signup user WITH explicit delivery address right near R001
    user_lat, user_lng = r001.lat, r001.lng
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "coords_user@example.com",
            "password": "StrongPassword123!",
            "diet": "nonveg",
            "allergens": [],
            "city": "Bengaluru",
            "budget_inr": 500,
            "address": {
                "label": "Home",
                "street_line": "Near R001",
                "city": "Bengaluru",
                "lat": user_lat,
                "lng": user_lng,
            },
        },
    )
    assert signup.status_code == 201
    h_user = {"Authorization": f"Bearer {signup.json()['token']}"}
    detail_user = client.get("/api/restaurants/R001", headers=h_user)
    assert detail_user.status_code == 200
    assert detail_user.json()["location_source"] == "user_coordinates"
    assert detail_user.json()["distance_km"] == 0.0

    # 2. Eval-token user WITHOUT delivery address -> deterministic city centroid fallback
    h_eval = _eval_headers(client, diet="nonveg", city="Bengaluru", budget=500)
    detail_eval = client.get("/api/restaurants/R001", headers=h_eval)
    assert detail_eval.status_code == 200
    c_lat, c_lng = CITY_CENTROIDS["Bengaluru"]
    expected_dist = round(haversine_distance_km(r001.lat, r001.lng, c_lat, c_lng) * 1.30, 2)
    assert detail_eval.json()["location_source"] == "city_centroid_fallback"
    assert detail_eval.json()["distance_km"] == expected_dist


@pytest.mark.parametrize(
    "lat1,lng1,lat2,lng2",
    [
        (math.nan, 77.59, 12.97, 77.59),
        (12.97, math.inf, 12.97, 77.59),
        (12.97, 77.59, -math.inf, 77.59),
        (12.97, 77.59, 12.97, math.nan),
        (90.1, 77.59, 12.97, 77.59),
        (-91.0, 77.59, 12.97, 77.59),
        (12.97, 180.1, 12.97, 77.59),
        (12.97, 77.59, 12.97, -181.0),
    ],
)
def test_eta_service_rejects_invalid_coordinates(lat1: float, lng1: float, lat2: float, lng2: float) -> None:
    with pytest.raises(ValueError):
        haversine_distance_km(lat1, lng1, lat2, lng2)
    with pytest.raises(ValueError):
        calculate_eta(lat1, lng1, lat2, lng2, 15)


def test_anonymous_multi_city_search_matches_db_open_count(client: TestClient, db_session: Session) -> None:
    expected_open = db_session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))
    )
    resp = client.get("/api/restaurants", params={"page_size": 50})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == expected_open
    cities_seen = {r["city"] for r in body["items"]}
    assert len(cities_seen) >= 2


def test_relevance_ranking_is_deterministic_with_id_tie_breaker(client: TestClient) -> None:
    resp = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "sort_by": "relevance", "page_size": 50},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) > 1

    # Recompute exact documented relevance score and verify monotonic DESC + id ASC tie-break
    keys = []
    for item in items:
        eta_comp = 1.0 - min(item["eta_minutes"], 60) / 60.0
        score = 0.45 * 1.0 + 0.25 * (item["rating"] / 5.0) + 0.20 * eta_comp
        keys.append((-round(score, 6), item["id"]))
    assert keys == sorted(keys)


def test_budget_awareness_metadata_without_hard_exclusion(client: TestClient) -> None:
    # 1. Anonymous -> within_profile_budget is null
    anon = client.get("/api/restaurants", params={"city": "Hyderabad", "page_size": 50})
    assert anon.status_code == 200
    assert all(r["within_profile_budget"] is None for r in anon.json()["items"])

    # 2. Very low profile budget (₹50) -> returns restaurants with within_profile_budget=False (NOT hard-excluded)
    low_h = _eval_headers(client, diet="nonveg", city="Hyderabad", budget=50)
    low = client.get("/api/restaurants", headers=low_h, params={"page_size": 50})
    assert low.status_code == 200
    assert low.json()["total"] > 0
    assert all(r["within_profile_budget"] is False for r in low.json()["items"])

    # 3. High profile budget (₹5000) -> within_profile_budget=True and explicit high-value search allowed
    high_h = _eval_headers(client, diet="nonveg", city="Hyderabad", budget=5000)
    high = client.get("/api/restaurants", headers=high_h, params={"query": "Paneer Biryani", "page_size": 50})
    assert high.status_code == 200
    assert high.json()["total"] > 0
    assert all(r["within_profile_budget"] is True for r in high.json()["items"])

    # 4. No profile budget -> within_profile_budget is null
    none_h = _eval_headers(client, diet="nonveg", city="Hyderabad", budget=None)
    no_b = client.get("/api/restaurants", headers=none_h, params={"page_size": 50})
    assert no_b.status_code == 200
    assert all(r["within_profile_budget"] is None for r in no_b.json()["items"])
