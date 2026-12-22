"""Stage 8.5 tests: Centralized Authorization Policy."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import Address, Cart, User, UserProfile
from app.policy.authorization_policy import (
    assert_address_owner,
    assert_authenticated_user_active,
    assert_cart_owner,
    assert_profile_owner,
    assert_resource_owner,
)


def _create_eval_user(client: TestClient, *, city: str = "Bengaluru") -> tuple[str, dict[str, str], uuid.UUID]:
    r = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": [], "city": city, "budget": 1000},
    )
    assert r.status_code == 200
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    prof = client.get("/api/profile", headers=headers).json()
    return token, headers, uuid.UUID(prof["user_id"])


def test_owner_passes_and_cross_user_rejected(db_session: Session, client: TestClient) -> None:
    _, headers_a, uid_a = _create_eval_user(client)
    _, _, uid_b = _create_eval_user(client)

    user_a = db_session.get(User, uid_a)
    user_b = db_session.get(User, uid_b)
    assert user_a is not None and user_b is not None

    # Generic owner check
    assert_resource_owner(uid_a, uid_a, resource_type="order")
    with pytest.raises(AppError) as exc:
        assert_resource_owner(uid_b, uid_a, resource_type="order")
    assert exc.value.status_code == 403
    assert exc.value.code == "FORBIDDEN"

    # Profile owner check
    prof_a = db_session.query(UserProfile).filter_by(user_id=uid_a).one()
    assert_profile_owner(prof_a, user_a)
    with pytest.raises(AppError) as p_exc:
        assert_profile_owner(prof_a, user_b)
    assert p_exc.value.status_code == 403

    # Cart owner check
    assert client.get("/api/cart", headers=headers_a).status_code == 200
    cart_a = db_session.query(Cart).filter_by(user_id=uid_a).one()
    assert_cart_owner(cart_a, user_a)
    with pytest.raises(AppError) as c_exc:
        assert_cart_owner(cart_a, user_b)
    assert c_exc.value.status_code == 403

    # Address owner check (None and foreign owner both rejected with 403)
    addr_a = Address(
        user_id=uid_a,
        label="Home",
        street_line="1 Test Street",
        city="Bengaluru",
        lat=12.97,
        lng=77.59,
    )
    db_session.add(addr_a)
    db_session.commit()
    assert_address_owner(addr_a, user_a)
    with pytest.raises(AppError) as a_exc:
        assert_address_owner(addr_a, user_b)
    assert a_exc.value.status_code == 403
    with pytest.raises(AppError) as none_exc:
        assert_address_owner(None, user_a)
    assert none_exc.value.status_code == 403


def test_cross_user_cart_and_address_isolation_api(client: TestClient) -> None:
    _, headers_a, uid_a = _create_eval_user(client)
    _, headers_b, _ = _create_eval_user(client)

    # User A adds an item and creates an address
    add = client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0001", "quantity": 1})
    assert add.status_code == 200
    addr_a = client.post(
        "/api/addresses",
        headers=headers_a,
        json={
            "label": "Home",
            "street_line": "10 MG Road",
            "city": "Bengaluru",
            "lat": 12.97,
            "lng": 77.59,
            "set_default": True,
        },
    )
    assert addr_a.status_code == 201
    addr_a_id = addr_a.json()["id"]

    # User B cannot see or mutate User A's cart
    cart_b = client.get("/api/cart", headers=headers_b).json()
    assert cart_b["items"] == []
    patch_b = client.patch("/api/cart/items/D0001", headers=headers_b, json={"quantity": 5})
    assert patch_b.status_code == 404
    assert client.get("/api/cart", headers=headers_a).json()["items"][0]["quantity"] == 1

    # User B cannot use User A's address as default_address_id
    hijack = client.patch("/api/profile", headers=headers_b, json={"default_address_id": addr_a_id})
    assert hijack.status_code == 403
    assert hijack.json()["error"]["code"] == "FORBIDDEN"

    # Client-supplied user_id cannot override authenticated identity on cart mutation
    spoof = client.post(
        "/api/cart/items",
        headers=headers_b,
        json={"dish_id": "D0001", "quantity": 1, "user_id": str(uid_a)},
    )
    assert spoof.status_code == 422


def test_revoked_expired_inactive_and_malformed_tokens(client: TestClient, db_session: Session) -> None:
    tok, headers, uid = _create_eval_user(client)

    # Inactive user rejected with 401
    user = db_session.get(User, uid)
    assert user is not None
    user.is_active = False
    db_session.commit()
    with pytest.raises(AppError) as inact_exc:
        assert_authenticated_user_active(user)
    assert inact_exc.value.status_code == 401
    assert client.get("/api/cart", headers=headers).status_code == 401

    # Re-activate and test logout revocation
    user.is_active = True
    db_session.commit()
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/cart", headers=headers).status_code == 401

    # Expired token rejected
    settings = get_settings()
    expired_jwt = jwt.encode(
        {
            "sub": str(uid),
            "jti": uuid.uuid4().hex,
            "iat": int((datetime.now(UTC) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(UTC) - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert client.get("/api/cart", headers={"Authorization": f"Bearer {expired_jwt}"}).status_code == 401

    # Malformed headers rejected
    assert client.get("/api/cart", headers={"Authorization": "Basic abc123"}).status_code == 401
    assert client.get("/api/cart", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401

    # Anonymous catalogue access remains compatible
    assert client.get("/api/restaurants").status_code == 200
    assert client.get("/api/restaurants/R001").status_code == 200
