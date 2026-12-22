"""Tests 14–19: Exact POST /api/eval/token contract, isolation, enums, validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.constants import CITY_CENTROIDS


def test_eval_token_exact_request_and_response(client: TestClient) -> None:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Pune",
            "budget": 500,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    # Exact response keys: ONLY {"token": "..."}
    assert list(body.keys()) == ["token"]
    assert isinstance(body["token"], str) and len(body["token"]) > 20

    prof_resp = client.get("/api/profile", headers={"Authorization": f"Bearer {body['token']}"})
    assert prof_resp.status_code == 200
    prof = prof_resp.json()
    assert prof["is_eval_user"] is True
    assert prof["diet"] == "veg"
    assert prof["allergens"] == ["peanut"]
    assert prof["city"] == "Pune"
    assert prof["budget_inr"] == 500
    assert prof["default_address_id"] is None
    assert prof["resolved_location"]["location_source"] == "city_centroid_fallback"
    assert (prof["resolved_location"]["lat"], prof["resolved_location"]["lng"]) == CITY_CENTROIDS["Pune"]


def test_eval_token_creates_fresh_user_every_request(client: TestClient) -> None:
    payload = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 400}
    r1 = client.post("/api/eval/token", json=payload)
    r2 = client.post("/api/eval/token", json=payload)
    assert r1.status_code == 200 and r2.status_code == 200

    t1, t2 = r1.json()["token"], r2.json()["token"]
    assert t1 != t2

    p1 = client.get("/api/profile", headers={"Authorization": f"Bearer {t1}"}).json()
    p2 = client.get("/api/profile", headers={"Authorization": f"Bearer {t2}"}).json()
    assert p1["user_id"] != p2["user_id"]
    assert p1["email"] != p2["email"]


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_all_four_profile_diet_enums(client: TestClient, diet: str) -> None:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": "Delhi", "budget": 450},
    )
    assert resp.status_code == 200
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {resp.json()['token']}"}).json()
    assert prof["diet"] == diet


def test_eval_token_rejects_dish_veg_type_egg_as_profile_diet(client: TestClient) -> None:
    # Profile uses 'eggetarian', NOT dish veg_type 'egg'
    resp = client.post(
        "/api/eval/token",
        json={"diet": "egg", "allergens": [], "city": "Delhi", "budget": 450},
    )
    assert resp.status_code == 422


@pytest.mark.parametrize("bad_budget", [-100, -1, 0])
def test_eval_token_negative_or_zero_budget_rejected(client: TestClient, bad_budget: int) -> None:
    resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Pune", "budget": bad_budget},
    )
    assert resp.status_code == 422


def test_eval_token_unsupported_city_rejected(client: TestClient) -> None:
    resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Atlantis", "budget": 500},
    )
    assert resp.status_code == 422


def test_eval_token_fish_allergen_profile_persistence(client: TestClient) -> None:
    resp = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": ["fish", "Shellfish"], "city": "Chennai", "budget": 800},
    )
    assert resp.status_code == 200
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {resp.json()['token']}"}).json()
    assert prof["allergens"] == ["fish", "shellfish"]
