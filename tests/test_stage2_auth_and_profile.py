"""Tests 6–13: Auth, JWT errors, profile CRUD, cross-user isolation, composite FK."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.security import create_access_token
from app.core.constants import CITY_CENTROIDS, ProfileDiet
from app.db.models import Address, User, UserProfile


def _signup(client: TestClient, email: str, password: str = "StrongPass123!", **overrides):
    payload = {
        "email": email,
        "password": password,
        "full_name": "Test User",
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Bengaluru",
        "budget_inr": 400,
    }
    payload.update(overrides)
    return client.post("/api/auth/signup", json=payload)


def test_signup_and_profile_retrieval(client: TestClient) -> None:
    resp = _signup(
        client,
        "alice@example.com",
        address={
            "label": "Home",
            "street_line": "12 MG Road",
            "city": "Bengaluru",
            "lat": 12.9716,
            "lng": 77.5946,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "token" in data
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["is_eval_user"] is False

    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {data['token']}"})
    assert prof.status_code == 200
    body = prof.json()
    assert body["diet"] == "veg"
    assert body["allergens"] == ["peanut"]
    assert body["city"] == "Bengaluru"
    assert body["budget_inr"] == 400
    assert body["default_address_id"] is not None
    assert body["resolved_location"]["location_source"] == "user_coordinates"


def test_login_success_and_incorrect_password(client: TestClient) -> None:
    signup = _signup(client, "bob@example.com", password="CorrectPassword9!")
    assert signup.status_code == 201

    ok = client.post("/api/auth/login", json={"email": "bob@example.com", "password": "CorrectPassword9!"})
    assert ok.status_code == 200
    assert "token" in ok.json()

    bad = client.post("/api/auth/login", json={"email": "bob@example.com", "password": "WrongPassword!"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_invalid_bearer_token(client: TestClient) -> None:
    missing = client.get("/api/profile")
    assert missing.status_code == 401

    invalid = client.get("/api/profile", headers={"Authorization": "Bearer not-a-valid-jwt"})
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "UNAUTHORIZED"


def test_expired_token(client: TestClient) -> None:
    signup = _signup(client, "expired@example.com")
    assert signup.status_code == 201
    user_id = uuid.UUID(signup.json()["user"]["id"])

    expired_jwt = create_access_token(user_id, expires_minutes=-5)
    resp = client.get("/api/profile", headers={"Authorization": f"Bearer {expired_jwt}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"


def test_user_profile_crud_and_address_crud(client: TestClient) -> None:
    signup = _signup(client, "carol@example.com", diet="eggetarian", city="Mumbai", budget_inr=600)
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['token']}"}

    # Without address -> deterministic city centroid fallback
    prof0 = client.get("/api/profile", headers=headers).json()
    assert prof0["diet"] == "eggetarian"
    assert prof0["resolved_location"]["location_source"] == "city_centroid_fallback"
    assert (prof0["resolved_location"]["lat"], prof0["resolved_location"]["lng"]) == CITY_CENTROIDS["Mumbai"]

    # Create address with invalid latitude rejected
    bad_addr = client.post(
        "/api/addresses",
        headers=headers,
        json={"label": "Bad", "street_line": "X", "city": "Mumbai", "lat": 95.0, "lng": 72.8},
    )
    assert bad_addr.status_code == 422

    # Create valid address and set as default
    addr_resp = client.post(
        "/api/addresses",
        headers=headers,
        json={"label": "Office", "street_line": "BKC Block A", "city": "Mumbai", "lat": 19.065, "lng": 72.868, "set_default": True},
    )
    assert addr_resp.status_code == 201
    addr_id = addr_resp.json()["id"]

    # Update profile
    upd = client.patch(
        "/api/profile",
        headers=headers,
        json={"diet": "jain", "allergens": ["gluten", "Dairy"], "budget_inr": 350},
    )
    assert upd.status_code == 200
    assert upd.json()["diet"] == "jain"
    assert upd.json()["allergens"] == ["gluten", "dairy"]
    assert upd.json()["budget_inr"] == 350
    assert upd.json()["default_address_id"] == addr_id
    assert upd.json()["resolved_location"]["location_source"] == "user_coordinates"

    # Delete address -> ON DELETE SET NULL (default_address_id) clears default cleanly
    del_resp = client.delete(f"/api/addresses/{addr_id}", headers=headers)
    assert del_resp.status_code == 204
    prof_after = client.get("/api/profile", headers=headers).json()
    assert prof_after["default_address_id"] is None
    assert prof_after["resolved_location"]["location_source"] == "city_centroid_fallback"


def test_cross_user_access_and_foreign_default_address_rejection(client: TestClient) -> None:
    alice = _signup(client, "alice2@example.com").json()
    bob = _signup(client, "bob2@example.com").json()
    h_alice = {"Authorization": f"Bearer {alice['token']}"}
    h_bob = {"Authorization": f"Bearer {bob['token']}"}

    addr_a = client.post(
        "/api/addresses",
        headers=h_alice,
        json={"label": "Home", "street_line": "1 Indiranagar", "city": "Bengaluru", "lat": 12.97, "lng": 77.64},
    ).json()

    # Bob cannot see or delete Alice's address
    assert client.get("/api/addresses", headers=h_bob).json() == []
    assert client.delete(f"/api/addresses/{addr_a['id']}", headers=h_bob).status_code == 404

    # Bob cannot set Alice's address as his default_address_id
    hijack = client.patch("/api/profile", headers=h_bob, json={"default_address_id": addr_a["id"]})
    assert hijack.status_code == 403


def test_db_composite_fk_blocks_foreign_default_address(db_session: Session) -> None:
    u1 = User(email="fk1@example.com", password_hash="x", is_eval_user=False)
    u2 = User(email="fk2@example.com", password_hash="x", is_eval_user=False)
    db_session.add_all([u1, u2])
    db_session.flush()

    addr_u1 = Address(user_id=u1.id, label="Home", street_line="Street 1", city="Pune", lat=18.52, lng=73.85)
    db_session.add(addr_u1)
    db_session.flush()

    # Attempt to bind u2's profile to u1's address directly in PostgreSQL
    bad_profile = UserProfile(
        user_id=u2.id,
        diet=ProfileDiet.VEG,
        allergens=[],
        city="Pune",
        default_address_id=addr_u1.id,
    )
    db_session.add(bad_profile)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_active_delivery_city_consistency_rules(client: TestClient) -> None:
    # 1. Signup with mismatched profile city vs default address city -> 422 CITY_MISMATCH
    mismatch = _signup(
        client,
        "city_mismatch@example.com",
        city="Bengaluru",
        address={"label": "Home", "street_line": "Marine Drive", "city": "Mumbai", "lat": 18.94, "lng": 72.82},
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "CITY_MISMATCH"

    # 2. Valid signup in Bengaluru with Bengaluru default address
    ok = _signup(
        client,
        "city_ok@example.com",
        city="Bengaluru",
        address={"label": "Home", "street_line": "Indiranagar", "city": "Bengaluru", "lat": 12.97, "lng": 77.64},
    )
    assert ok.status_code == 201
    headers = {"Authorization": f"Bearer {ok.json()['token']}"}
    blr_addr_id = ok.json()["user"]["profile"]["default_address_id"]

    # 3. Changing profile city alone while default address is in Bengaluru -> 422 CITY_MISMATCH
    bad_city_change = client.patch("/api/profile", headers=headers, json={"city": "Pune"})
    assert bad_city_change.status_code == 422
    assert bad_city_change.json()["error"]["code"] == "CITY_MISMATCH"

    # 4. Storing a second address in Pune WITHOUT set_default keeps active city Bengaluru
    pune_addr = client.post(
        "/api/addresses",
        headers=headers,
        json={"label": "Office", "street_line": "Hinjewadi", "city": "Pune", "lat": 18.59, "lng": 73.73, "set_default": False},
    )
    assert pune_addr.status_code == 201
    pune_addr_id = pune_addr.json()["id"]
    prof_after_add = client.get("/api/profile", headers=headers).json()
    assert prof_after_add["city"] == "Bengaluru"
    assert prof_after_add["default_address_id"] == blr_addr_id

    # 5. Switching default_address_id to Pune address syncs profile city & resolved_location
    switched = client.patch("/api/profile", headers=headers, json={"default_address_id": pune_addr_id})
    assert switched.status_code == 200
    assert switched.json()["city"] == "Pune"
    assert switched.json()["resolved_location"]["city"] == "Pune"
    assert switched.json()["resolved_location"]["location_source"] == "user_coordinates"

    # 6. Contradictory explicit city + default_address_id -> 422 CITY_MISMATCH
    conflict = client.patch(
        "/api/profile",
        headers=headers,
        json={"city": "Delhi", "default_address_id": blr_addr_id},
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "CITY_MISMATCH"

    # 7. Adding a new address in Hyderabad with set_default=True syncs profile city
    hyd_addr = client.post(
        "/api/addresses",
        headers=headers,
        json={"label": "Travel", "street_line": "HITEC City", "city": "Hyderabad", "lat": 17.44, "lng": 78.37, "set_default": True},
    )
    assert hyd_addr.status_code == 201
    prof_hyd = client.get("/api/profile", headers=headers).json()
    assert prof_hyd["city"] == "Hyderabad"
    assert prof_hyd["resolved_location"]["city"] == "Hyderabad"


def test_duplicate_signup_and_concurrent_unique_violation(client: TestClient, db_session: Session, monkeypatch) -> None:
    first = _signup(client, "dup@example.com")
    assert first.status_code == 201

    second = _signup(client, "dup@example.com")
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EMAIL_EXISTS"

    # Simulate a race condition where pre-check misses and PostgreSQL raises SQLSTATE 23505 on commit.
    from app.schemas.auth import SignupRequest
    from app.services import auth_service

    class _FakePgUniqueError:
        sqlstate = "23505"

    original_commit = db_session.commit
    called = {"once": False}

    def _raise_unique_on_first_commit():
        if not called["once"]:
            called["once"] = True
            raise IntegrityError("INSERT INTO users", {}, _FakePgUniqueError())
        return original_commit()

    monkeypatch.setattr(db_session, "commit", _raise_unique_on_first_commit)
    payload = SignupRequest(
        email="race@example.com",
        password="StrongPassword123!",
        diet="veg",
        allergens=[],
        city="Pune",
    )
    with pytest.raises(auth_service.AppError) as exc_info:
        auth_service.signup_user(db_session, payload)
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "EMAIL_EXISTS"
    assert "INSERT INTO" not in exc_info.value.message
