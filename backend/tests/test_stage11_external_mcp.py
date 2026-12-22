"""Stage 11 external MCP client integration & authentication tests.

Connects through the official Python MCP SDK Streamable HTTP client
(ClientSession + streamable_http_client) to the mounted /mcp/ endpoint.
Uses only the isolated twiggy_genie_test database.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import anyio
import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import ConfirmationStatus
from app.db.models import OrderConfirmation, User
from app.mcp.server import EXACT_MCP_TOOL_NAMES
from app.services.order_service import hash_secure_token


def _create_eval_user(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Pune",
    budget: int = 5000,
) -> tuple[str, dict[str, str], uuid.UUID]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    uid = uuid.UUID(client.get("/api/profile", headers=headers).json()["user_id"])
    return token, headers, uid


def _with_mcp(client: TestClient, token: str, coro_fn):
    async def _runner():
        base_url = "http://testserver"
        http_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=client.app),
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            follow_redirects=True,
        )
        async with http_client:
            async with streamable_http_client(
                url=f"{base_url}/mcp/",
                http_client=http_client,
            ) as (read_stream, write_stream, _):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    return await coro_fn(session)

    return anyio.run(_runner)


def _parse_mcp(result) -> dict:
    assert result.content, "Expected non-empty MCP tool response"
    text = result.content[0].text
    if result.isError and "{" in text and not text.lstrip().startswith("{"):
        text = text[text.index("{"):]
    return json.loads(text)


def test_stage11_auth_matrix_missing_invalid_expired_revoked_valid(
    client: TestClient,
    db_session: Session,
) -> None:
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert client.post("/mcp/", json=payload).status_code == 401
    assert client.post("/mcp/", headers={"Authorization": "Bearer garbage"}, json=payload).status_code == 401

    settings = get_settings()
    tok, headers, uid = _create_eval_user(client)
    expired = jwt.encode(
        {
            "sub": str(uid),
            "jti": uuid.uuid4().hex,
            "iat": int((datetime.now(UTC) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(UTC) - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert client.post("/mcp/", headers={"Authorization": f"Bearer {expired}"}, json=payload).status_code == 401

    # Valid token discovers exact 8 tools with additionalProperties: false
    async def _discover(session: ClientSession):
        tools = (await session.list_tools()).tools
        assert len(tools) == 8
        assert set(t.name for t in tools) == set(EXACT_MCP_TOOL_NAMES)
        for t in tools:
            assert t.inputSchema.get("additionalProperties") is False
            assert "user_id" not in t.inputSchema.get("properties", {})
            assert "acknowledge_uncertain_allergen" not in t.inputSchema.get("properties", {})

    _with_mcp(client, tok, _discover)

    # Revoke token via logout -> /mcp/ rejects with 401
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.post("/mcp/", headers=headers, json=payload).status_code == 401
    # Confirm user row remains intact
    assert db_session.get(User, uid) is not None


def test_stage11_all_eight_tools_and_confirmation_lifecycle_and_isolation(
    client: TestClient,
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tok_a, headers_a, _ = _create_eval_user(client, diet="veg", allergens=[], city="Hyderabad", budget=5000)
    tok_b, _, _ = _create_eval_user(client, diet="veg", allergens=[], city="Hyderabad", budget=5000)
    caplog.set_level(logging.INFO, logger="twiggy_genie.mcp")

    order_id = ""
    conf_used = ""

    async def _full_eight_tool_flow(session: ClientSession):
        nonlocal order_id, conf_used
        # 1. search_restaurants
        s_res = await session.call_tool("search_restaurants", {"city": "Hyderabad", "only_open": True})
        assert not s_res.isError
        search_data = _parse_mcp(s_res)
        assert search_data["total"] > 0
        rest_id = "R004"

        # 2. get_menu
        m_res = await session.call_tool("get_menu", {"restaurant_id": rest_id})
        assert not m_res.isError
        menu_data = _parse_mcp(m_res)
        assert "description" not in menu_data["restaurant"]
        dish_id = next(d["id"] for d in menu_data["dishes"] if d["id"] == "D0076")

        # 3. add_to_cart (qty 1 = 343 INR)
        a_res = await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
        assert not a_res.isError

        # 4. view_cart
        v_res = await session.call_tool("view_cart", {})
        assert not v_res.isError
        assert _parse_mcp(v_res)["grand_total_inr"] == 343

        # 5. preview_order (creates confirmation)
        p_res = await session.call_tool("preview_order", {})
        assert not p_res.isError
        prev = _parse_mcp(p_res)
        conf_used = prev["confirmation_id"]
        assert prev["requires_high_value_approval"] is False

        # Missing/invalid confirmation rejected
        miss = await session.call_tool("place_order", {"idempotency_key": "s11-miss"})
        assert miss.isError
        bad = await session.call_tool(
            "place_order",
            {"confirmation_id": "x" * 24, "idempotency_key": "s11-bad"},
        )
        assert bad.isError
        assert _parse_mcp(bad)["error_code"] == "CONFIRMATION_INVALID"

        # Spoofed user_id / high_value_confirmed rejected
        spoof_u = await session.call_tool("view_cart", {"user_id": str(uuid.uuid4())})
        assert spoof_u.isError
        assert _parse_mcp(spoof_u)["error_code"] == "INVALID_INPUT"
        spoof_hv = await session.call_tool(
            "place_order",
            {"confirmation_id": conf_used, "idempotency_key": "s11-hv", "high_value_confirmed": True},
        )
        assert spoof_hv.isError
        assert _parse_mcp(spoof_hv)["error_code"] == "INVALID_INPUT"

        # 6. place_order
        pl_res = await session.call_tool(
            "place_order",
            {"confirmation_id": conf_used, "idempotency_key": "s11-ok-1"},
        )
        assert not pl_res.isError
        order = _parse_mcp(pl_res)
        order_id = order["order_id"]
        assert order["status"] == "PLACED"

        # Reused confirmation with new key rejected
        reuse = await session.call_tool(
            "place_order",
            {"confirmation_id": conf_used, "idempotency_key": "s11-ok-2"},
        )
        assert reuse.isError
        assert _parse_mcp(reuse)["error_code"] == "CONFIRMATION_ALREADY_USED"

        # 7. track_order
        t_res = await session.call_tool("track_order", {"order_id": order_id})
        assert not t_res.isError
        assert _parse_mcp(t_res)["status"] == "PLACED"

    _with_mcp(client, tok_a, _full_eight_tool_flow)

    # Cross-user isolation: User B cannot view User A's cart/order or cancel it
    async def _user_b_denied(session: ClientSession):
        assert _parse_mcp(await session.call_tool("view_cart", {}))["items"] == []
        t_b = await session.call_tool("track_order", {"order_id": order_id})
        assert t_b.isError
        assert _parse_mcp(t_b)["error_code"] == "ORDER_NOT_FOUND"
        c_b = await session.call_tool("cancel_order", {"order_id": order_id})
        assert c_b.isError
        assert _parse_mcp(c_b)["error_code"] == "ORDER_NOT_FOUND"

    _with_mcp(client, tok_b, _user_b_denied)

    # 8. cancel_order (owner succeeds)
    async def _user_a_cancel(session: ClientSession):
        c_res = await session.call_tool("cancel_order", {"order_id": order_id, "reason": "Stage 11 test"})
        assert not c_res.isError
        assert _parse_mcp(c_res)["status"] == "CANCELLED"

    _with_mcp(client, tok_a, _user_a_cancel)

    # Expired confirmation + cart-modified stale confirmation + high-value enforcement
    hv_conf = ""

    async def _expiry_stale_and_hv(session: ClientSession):
        nonlocal hv_conf
        await session.call_tool("add_to_cart", {"dish_id": "D0076", "quantity": 1})
        prev = _parse_mcp(await session.call_tool("preview_order", {}))
        exp_conf = prev["confirmation_id"]
        # Force expiration deterministically in isolated test DB
        row = db_session.query(OrderConfirmation).filter_by(token_hash=hash_secure_token(exp_conf)).one()
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db_session.commit()
        exp_res = await session.call_tool(
            "place_order",
            {"confirmation_id": exp_conf, "idempotency_key": "s11-exp"},
        )
        assert exp_res.isError
        assert _parse_mcp(exp_res)["error_code"] == "CONFIRMATION_EXPIRED"

        # Cart modification invalidates confirmation
        prev2 = _parse_mcp(await session.call_tool("preview_order", {}))
        stale_conf = prev2["confirmation_id"]
        await session.call_tool("add_to_cart", {"dish_id": "D0076", "quantity": 9})  # total 10 = 3430 INR
        stale_res = await session.call_tool(
            "place_order",
            {"confirmation_id": stale_conf, "idempotency_key": "s11-stale"},
        )
        assert stale_res.isError
        assert _parse_mcp(stale_res)["error_code"] == "CONFIRMATION_STALE"
        row_stale = db_session.query(OrderConfirmation).filter_by(token_hash=hash_secure_token(stale_conf)).one()
        assert row_stale.status == ConfirmationStatus.INVALIDATED

        # High-value > 2000 requires REST-only approval
        prev_hv = _parse_mcp(await session.call_tool("preview_order", {}))
        hv_conf = prev_hv["confirmation_id"]
        assert prev_hv["grand_total_inr"] == 3430
        assert prev_hv["requires_high_value_approval"] is True
        no_hv = await session.call_tool(
            "place_order",
            {"confirmation_id": hv_conf, "idempotency_key": "s11-hv-miss"},
        )
        assert no_hv.isError
        assert _parse_mcp(no_hv)["error_code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    _with_mcp(client, tok_a, _expiry_stale_and_hv)

    # Confirm REST-issued approval lets MCP complete the high-value order
    hv_tok = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": hv_conf, "expected_total_inr": 3430},
    ).json()["high_value_approval_token"]

    async def _hv_complete(session: ClientSession):
        ok_hv = await session.call_tool(
            "place_order",
            {
                "confirmation_id": hv_conf,
                "idempotency_key": "s11-hv-ok",
                "high_value_approval_token": hv_tok,
            },
        )
        assert not ok_hv.isError
        assert _parse_mcp(ok_hv)["high_value_approved"] is True

    _with_mcp(client, tok_a, _hv_complete)

    # Zero token leakage in logs
    logs = "\n".join(r.getMessage() for r in caplog.records) + str([r.__dict__ for r in caplog.records])
    assert tok_a not in logs
    assert tok_b not in logs
    assert conf_used not in logs
    assert hv_conf not in logs
    assert hv_tok not in logs
