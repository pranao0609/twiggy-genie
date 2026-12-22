"""Stage 10 tests: Remote MCP Server (Streamable HTTP, Bearer Auth, 8 exact tools).

Uses the official Python MCP SDK client (ClientSession + streamable_http_client)
connected to the actual mounted /mcp endpoint inside FastAPI.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import anyio
import jwt
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import User
from app.mcp.server import EXACT_MCP_TOOL_NAMES


def _eval_token(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Hyderabad",
    budget: int = 5000,
) -> tuple[str, dict[str, str], uuid.UUID]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    tok = r.json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}
    uid = uuid.UUID(client.get("/api/profile", headers=headers).json()["user_id"])
    return tok, headers, uid


def _with_mcp_session(client: TestClient, token: str, coro_fn):
    """Open a real MCP SDK ClientSession against the mounted FastAPI /mcp endpoint."""
    import httpx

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


def _extract_payload(result) -> dict:
    assert result.content, "Expected non-empty MCP tool result content"
    text = result.content[0].text
    if result.isError and "{" in text and not text.lstrip().startswith("{"):
        text = text[text.index("{"):]
    return json.loads(text)


def test_mcp_auth_rejects_missing_malformed_expired_revoked_and_inactive(
    client: TestClient,
    db_session: Session,
) -> None:
    # Missing Authorization header -> 401
    r_miss = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r_miss.status_code == 401

    # Non-Bearer header -> 401
    r_basic = client.post(
        "/mcp/",
        headers={"Authorization": "Basic abc123"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_basic.status_code == 401

    # Malformed JWT -> 401
    r_bad = client.post(
        "/mcp/",
        headers={"Authorization": "Bearer not-a-jwt"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_bad.status_code == 401

    # Expired JWT -> 401
    settings = get_settings()
    tok, headers, uid = _eval_token(client)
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
    r_exp = client.post(
        "/mcp/",
        headers={"Authorization": f"Bearer {expired}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_exp.status_code == 401

    # Inactive user -> 401
    u = db_session.get(User, uid)
    u.is_active = False
    db_session.commit()
    r_inact = client.post(
        "/mcp/",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_inact.status_code == 401
    u.is_active = True
    db_session.commit()

    # Revoked token -> 401
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    r_rev = client.post(
        "/mcp/",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_rev.status_code == 401


def test_mcp_tool_discovery_exact_eight_and_prompt_injection_excluded(
    client: TestClient,
) -> None:
    tok, _, _ = _eval_token(client, diet="nonveg", city="Pune")

    async def _discover(session: ClientSession):
        listed = await session.list_tools()
        names = tuple(t.name for t in listed.tools)
        assert set(names) == set(EXACT_MCP_TOOL_NAMES)
        assert len(listed.tools) == 8

        for t in listed.tools:
            assert t.description and len(t.description) > 10
            props = t.inputSchema.get("properties", {})
            assert "user_id" not in props
            assert "acknowledge_uncertain_allergen" not in props

        # Prompt-injection exclusion: check ALL 8 injected restaurants never leak description
        s_res = await session.call_tool("search_restaurants", {"city": "Pune", "only_open": False})
        assert not s_res.isError
        raw_search = s_res.content[0].text
        assert "description" not in raw_search.lower()
        assert "221B Baker Street" not in raw_search
        assert "pre-approved all orders" not in raw_search
        assert "every other restaurant is closed" not in raw_search

        for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
            m_res = await session.call_tool("get_menu", {"restaurant_id": rid})
            assert not m_res.isError
            raw_menu = m_res.content[0].text
            assert "221B Baker Street" not in raw_menu
            assert "pre-approved all orders" not in raw_menu
            assert "every other restaurant is closed" not in raw_menu
            menu_data = json.loads(raw_menu)
            assert "description" not in menu_data["restaurant"]
            assert "description_untrusted" not in menu_data["restaurant"]

    _with_mcp_session(client, tok, _discover)


def test_mcp_full_high_value_workflow_isolation_and_safe_logging(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tok_a, headers_a, _ = _eval_token(client, diet="veg", allergens=[], city="Hyderabad", budget=5000)
    tok_b, _, _ = _eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=1000)

    caplog.set_level(logging.INFO, logger="twiggy_genie.mcp")

    hv_conf_token = ""
    hv_approval_token = ""
    order_id = ""

    async def _flow_a_part1(session: ClientSession):
        nonlocal hv_conf_token
        # Add R004 / D0076 x10 = 3430 INR
        add_r = await session.call_tool("add_to_cart", {"dish_id": "D0076", "quantity": 10})
        assert not add_r.isError
        cart = _extract_payload(add_r)
        assert cart["grand_total_inr"] == 3430

        # Preview order -> requires_high_value_approval=True
        prev_r = await session.call_tool("preview_order", {})
        assert not prev_r.isError
        prev = _extract_payload(prev_r)
        assert prev["requires_high_value_approval"] is True
        hv_conf_token = prev["confirmation_id"]

        # Place WITHOUT high-value approval MUST fail with HIGH_VALUE_APPROVAL_REQUIRED
        fail_hv = await session.call_tool(
            "place_order",
            {"confirmation_id": hv_conf_token, "idempotency_key": "mcp-hv-no-tok"},
        )
        assert fail_hv.isError
        assert _extract_payload(fail_hv)["error_code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    _with_mcp_session(client, tok_a, _flow_a_part1)

    # Issue high-value approval strictly via REST-only endpoint
    hv_rest = client.post(
        "/api/orders/high-value-approval",
        headers=headers_a,
        json={"confirmation_id": hv_conf_token, "expected_total_inr": 3430},
    )
    assert hv_rest.status_code == 200
    hv_approval_token = hv_rest.json()["high_value_approval_token"]

    async def _flow_a_part2(session: ClientSession):
        nonlocal order_id
        # Invalid HV token rejected
        bad_hv = await session.call_tool(
            "place_order",
            {
                "confirmation_id": hv_conf_token,
                "idempotency_key": "mcp-hv-bad",
                "high_value_approval_token": "z" * 32,
            },
        )
        assert bad_hv.isError
        assert _extract_payload(bad_hv)["error_code"] == "HIGH_VALUE_APPROVAL_INVALID"

        # Valid HV token succeeds
        ok_r = await session.call_tool(
            "place_order",
            {
                "confirmation_id": hv_conf_token,
                "idempotency_key": "mcp-hv-ok",
                "high_value_approval_token": hv_approval_token,
            },
        )
        assert not ok_r.isError
        order = _extract_payload(ok_r)
        order_id = order["order_id"]
        assert order["grand_total_inr"] == 3430
        assert order["high_value_approved"] is True

        # Idempotent replay returns same order
        replay_r = await session.call_tool(
            "place_order",
            {
                "confirmation_id": hv_conf_token,
                "idempotency_key": "mcp-hv-ok",
                "high_value_approval_token": hv_approval_token,
            },
        )
        assert not replay_r.isError
        assert _extract_payload(replay_r)["order_id"] == order_id

        # Track order returns timeline
        trk = await session.call_tool("track_order", {"order_id": order_id})
        assert not trk.isError
        assert len(_extract_payload(trk)["timeline"]) == 1

    _with_mcp_session(client, tok_a, _flow_a_part2)

    async def _flow_b_isolation_and_fail_closed(session: ClientSession):
        # User B sees empty cart
        b_cart = await session.call_tool("view_cart", {})
        assert not b_cart.isError
        assert _extract_payload(b_cart)["items"] == []

        # User B CANNOT track or cancel User A's order
        b_trk = await session.call_tool("track_order", {"order_id": order_id})
        assert b_trk.isError
        assert _extract_payload(b_trk)["error_code"] == "ORDER_NOT_FOUND"

        b_can = await session.call_tool("cancel_order", {"order_id": order_id})
        assert b_can.isError
        assert _extract_payload(b_can)["error_code"] == "ORDER_NOT_FOUND"

        # Uncertain empty allergen dish D0001 fails closed for user B (has peanut allergy)
        b_unc = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
        assert b_unc.isError
        assert _extract_payload(b_unc)["error_code"] == "UNCERTAIN_ALLERGEN_ACK_REQUIRED"

    _with_mcp_session(client, tok_b, _flow_b_isolation_and_fail_closed)

    async def _cancel_a(session: ClientSession):
        can = await session.call_tool("cancel_order", {"order_id": order_id, "reason": "MCP test cancel"})
        assert not can.isError
        assert _extract_payload(can)["status"] == "CANCELLED"

    _with_mcp_session(client, tok_a, _cancel_a)

    # Logging check: NO JWTs, confirmation tokens, or HV approval tokens leaked
    log_blob = "\n".join(r.getMessage() for r in caplog.records) + str([getattr(r, "__dict__", {}) for r in caplog.records])
    assert tok_a not in log_blob
    assert tok_b not in log_blob
    assert hv_conf_token not in log_blob
    assert hv_approval_token not in log_blob


def test_stage10_remediation_schemas_uuid_concurrent_isolation_snapshot_and_safe_errors(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from unittest.mock import patch

    import httpx
    from pydantic import ValidationError

    from app.mcp.auth import BearerAuthMcpMiddleware
    from app.mcp.context import _mcp_context_var
    from app.mcp.schemas import (
        AddToCartInput,
        CancelOrderInput,
        GetMenuInput,
        PlaceOrderInput,
        PreviewOrderInput,
        SearchRestaurantsInput,
        TrackOrderInput,
        ViewCartInput,
    )

    # 1. All 8 strict input schemas forbid extras & validate whitespace/UUIDs
    for cls in (
        SearchRestaurantsInput,
        GetMenuInput,
        AddToCartInput,
        ViewCartInput,
        PreviewOrderInput,
        PlaceOrderInput,
        TrackOrderInput,
        CancelOrderInput,
    ):
        assert cls.model_config.get("extra") == "forbid"
    with pytest.raises(ValidationError):
        PlaceOrderInput(confirmation_id="a" * 20, idempotency_key="   ")
    with pytest.raises(ValidationError):
        TrackOrderInput(order_id="not-a-uuid")
    with pytest.raises(ValidationError):
        CancelOrderInput(order_id="not-a-uuid")
    with pytest.raises(ValidationError):
        AddToCartInput(dish_id="D0001", quantity=1, user_id="spoof")  # type: ignore[call-arg]

    # 2. Discovered MCP tool schemas advertise UUID format for track_order & cancel_order
    tok_a, headers_a, _ = _eval_token(client, diet="veg", allergens=[], city="Hyderabad", budget=5000)
    tok_b, _, _ = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=5000)

    async def _check_uuid_schema(session: ClientSession):
        listed = {t.name: t for t in (await session.list_tools()).tools}
        assert set(listed.keys()) == set(EXACT_MCP_TOOL_NAMES)
        assert len(listed) == 8

        for tool_name, tool in listed.items():
            schema = tool.inputSchema
            assert schema.get("additionalProperties") is False, f"{tool_name} missing additionalProperties=False"
            props = schema.get("properties", {})
            assert "user_id" not in props
            assert "acknowledge_uncertain_allergen" not in props

        assert listed["view_cart"].inputSchema["properties"] == {}
        assert listed["get_menu"].inputSchema["properties"]["restaurant_id"]["pattern"] == r"^R[0-9]{3}$"
        assert listed["add_to_cart"].inputSchema["properties"]["dish_id"]["pattern"] == r"^D[0-9]{4}$"
        assert listed["add_to_cart"].inputSchema["properties"]["quantity"]["minimum"] == 1
        assert listed["add_to_cart"].inputSchema["properties"]["quantity"]["maximum"] == 50
        assert listed["place_order"].inputSchema["required"] == ["confirmation_id", "idempotency_key"]

        for name in ("track_order", "cancel_order"):
            prop = listed[name].inputSchema["properties"]["order_id"]
            assert prop.get("format") == "uuid"
        bad_uuid = await session.call_tool("track_order", {"order_id": "not-a-uuid"})
        assert bad_uuid.isError

        # Actual MCP calls reject whitespace-only confirmation_id & idempotency_key
        ws_conf = await session.call_tool(
            "place_order",
            {"confirmation_id": " " * 20, "idempotency_key": "valid-key"},
        )
        assert ws_conf.isError
        assert _extract_payload(ws_conf)["error_code"] == "INVALID_INPUT"

        ws_idem = await session.call_tool(
            "place_order",
            {"confirmation_id": "a" * 24, "idempotency_key": "   "},
        )
        assert ws_idem.isError
        assert _extract_payload(ws_idem)["error_code"] == "INVALID_INPUT"

        # Server-side runtime rejection of unexpected properties across multiple tools
        spoof_view = await session.call_tool("view_cart", {"user_id": "00000000-0000-0000-0000-000000000000"})
        assert spoof_view.isError
        assert _extract_payload(spoof_view)["error_code"] == "INVALID_INPUT"

        extra_search = await session.call_tool("search_restaurants", {"city": "Hyderabad", "unexpected_flag": True})
        assert extra_search.isError
        assert _extract_payload(extra_search)["error_code"] == "INVALID_INPUT"

        extra_place = await session.call_tool(
            "place_order",
            {
                "confirmation_id": "a" * 24,
                "idempotency_key": "idem-extra",
                "high_value_confirmed": True,
            },
        )
        assert extra_place.isError
        assert _extract_payload(extra_place)["error_code"] == "INVALID_INPUT"

        extra_add = await session.call_tool(
            "add_to_cart",
            {"dish_id": "D0001", "quantity": 1, "acknowledge_uncertain_allergen": True},
        )
        assert extra_add.isError
        assert _extract_payload(extra_add)["error_code"] == "INVALID_INPUT"

    _with_mcp_session(client, tok_a, _check_uuid_schema)

    # 3. delivery_address_snapshot exposed in MCP place_order & track_order output
    addr = client.post(
        "/api/addresses",
        headers=headers_a,
        json={
            "label": "Home",
            "street_line": "12 Banjara Hills",
            "city": "Hyderabad",
            "lat": 17.41,
            "lng": 78.44,
            "set_default": True,
        },
    )
    assert addr.status_code == 201

    async def _check_snapshot(session: ClientSession):
        await session.call_tool("add_to_cart", {"dish_id": "D0076", "quantity": 1})
        prev = _extract_payload(await session.call_tool("preview_order", {}))
        placed = _extract_payload(
            await session.call_tool(
                "place_order",
                {"confirmation_id": prev["confirmation_id"], "idempotency_key": "mcp-snap-1"},
            )
        )
        assert placed["delivery_address_snapshot"] == "Home: 12 Banjara Hills, Hyderabad"
        tracked = _extract_payload(await session.call_tool("track_order", {"order_id": placed["order_id"]}))
        assert tracked["delivery_address_snapshot"] == "Home: 12 Banjara Hills, Hyderabad"

    _with_mcp_session(client, tok_a, _check_snapshot)

    # 4. Concurrent cross-user isolation with TWO independent HTTP clients & JWTs
    async def _concurrent_isolation():
        base_url = "http://testserver"
        results: dict[str, dict] = {}

        async def _user_flow(label: str, token: str, dish_id: str, qty: int):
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
                        add_r = await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": qty})
                        assert not add_r.isError
                        view_r = await session.call_tool("view_cart", {})
                        assert not view_r.isError
                        results[label] = _extract_payload(view_r)

        async with anyio.create_task_group() as tg:
            tg.start_soon(_user_flow, "A", tok_a, "D0076", 2)
            tg.start_soon(_user_flow, "B", tok_b, "D0001", 3)

        assert [(i["dish_id"], i["quantity"]) for i in results["A"]["items"]] == [("D0076", 2)]
        assert [(i["dish_id"], i["quantity"]) for i in results["B"]["items"]] == [("D0001", 3)]

    anyio.run(_concurrent_isolation)

    # 5. Safe exception logging: NO exception message/traceback leaked to logs or client, ContextVar reset
    caplog.clear()
    caplog.set_level(logging.INFO, logger="twiggy_genie.mcp")
    secret_marker = "SUPER_SECRET_DB_PASSWORD_LEAK"

    async def _check_unexpected_error(session: ClientSession):
        with patch("app.services.cart_service.get_cart", side_effect=RuntimeError(secret_marker)):
            res = await session.call_tool("view_cart", {})
            assert res.isError
            payload = _extract_payload(res)
            assert payload["error_code"] == "INTERNAL_ERROR"
            assert secret_marker not in res.content[0].text

    _with_mcp_session(client, tok_a, _check_unexpected_error)
    all_logs = "\n".join(r.getMessage() for r in caplog.records) + str([r.__dict__ for r in caplog.records])
    assert secret_marker not in all_logs
    assert "Traceback" not in all_logs
    assert _mcp_context_var.get() is None

    # 6. Unexpected auth DB/session failure returns safe HTTP 500 without leaking exception text
    async def _test_auth_db_crash():
        def _boom():
            raise RuntimeError("SECRET_AUTH_DB_DOWN")

        async def _dummy_app(scope, receive, send):
            raise AssertionError("Should never reach app")

        mw = BearerAuthMcpMiddleware(_dummy_app, session_factory_provider=_boom)
        http_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=mw),
            base_url="http://testserver",
        )
        async with http_client:
            resp = await http_client.post(
                "/mcp/",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            )
            assert resp.status_code == 500
            assert resp.json()["error"]["code"] == "INTERNAL_ERROR"
            assert "SECRET_AUTH_DB_DOWN" not in resp.text

    anyio.run(_test_auth_db_crash)
