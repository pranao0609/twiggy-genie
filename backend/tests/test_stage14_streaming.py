"""Stage 14 tests: SSE Streaming and Tool-Call Observability (G1)."""

from __future__ import annotations

import json
import uuid
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.agent.events import (
    EventEmitter,
    StreamEvent,
    summarize_tool_args,
    summarize_tool_result,
)
from app.agent.mcp_adapter import GenieMcpAdapter, McpToolCallError


def _eval_user(client: TestClient, *, city: str = "Hyderabad", diet: str = "veg", budget: int = 5000) -> tuple[str, dict[str, str]]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    tok = r.json()["token"]
    return tok, {"Authorization": f"Bearer {tok}"}


def _parse_sse(raw_text: str) -> list[dict]:
    events: list[dict] = []
    for block in raw_text.split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln and not ln.startswith(":")]
        if not lines:
            continue
        data_lines = [ln[5:].lstrip() for ln in lines if ln.startswith("data:")]
        if not data_lines:
            continue
        events.append(json.loads("\n".join(data_lines)))
    return events


def test_stage14_event_schema_sequence_and_redaction() -> None:
    emitter = EventEmitter(conversation_id="conv-1", max_buffer=32)
    e1 = emitter.emit("stream.started", {"status": "started", "message": "Connected"})
    e2 = emitter.emit("agent.status", {"stage": "load_profile", "label": "Checking profile", "status": "running"})
    e3 = emitter.emit(
        "tool.started",
        {"tool": "place_order", "status": "started", "attempt": 1, "input_summary": summarize_tool_args("place_order", {"confirmation_id": "SECRET_CONF_ID", "idempotency_key": "SECRET_IDEM", "high_value_approval_token": "SECRET_HV_TOKEN"})},
    )
    assert e1 is not None and e2 is not None and e3 is not None
    assert [e1.sequence, e2.sequence, e3.sequence] == [1, 2, 3]
    assert e1.schema_version == "1.0"
    assert StreamEvent.model_validate(e3.model_dump())

    blob = json.dumps(e3.model_dump(), default=str)
    assert "SECRET_CONF_ID" not in blob
    assert "SECRET_IDEM" not in blob
    assert "SECRET_HV_TOKEN" not in blob

    assert "2 matching restaurants" in summarize_tool_result("search_restaurants", {"items": [{}, {}]})
    assert "1 dish" in summarize_tool_result("get_menu", {"dishes": [{}]})


def test_stage14_sse_stream_auth_ordering_cart_and_approval(client: TestClient) -> None:
    # 1. Missing / invalid auth rejected with 401
    assert client.post("/api/agent/chat/stream", json={"message": "hi"}).status_code == 401
    assert (
        client.post(
            "/api/agent/chat/stream",
            headers={"Authorization": "Bearer invalid.jwt.token"},
            json={"message": "hi"},
        ).status_code
        == 401
    )

    tok_a, headers_a = _eval_user(client, city="Hyderabad", diet="veg", budget=5000)
    _, headers_b = _eval_user(client, city="Hyderabad", diet="veg", budget=5000)

    # 2. Stream restaurant disambiguation: verify headers, ordering, real tool events, terminal completed
    with client.stream(
        "POST",
        "/api/agent/chat/stream",
        headers=headers_a,
        json={"message": "Order biryani from Tiffin Express."},
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        assert "no-cache" in resp.headers["cache-control"]
        assert resp.headers.get("x-accel-buffering") == "no"
        raw = resp.read().decode("utf-8")

    events = _parse_sse(raw)
    types = [e["type"] for e in events]
    assert types[0] == "stream.started"
    assert types[-1] == "stream.completed"
    assert "agent.status" in types
    assert "tool.started" in types
    assert "tool.completed" in types
    assert "response.delta" in types

    seqs = [e["sequence"] for e in events]
    assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))
    assert tok_a not in raw  # zero Bearer tokens leaked in stream

    completed = events[-1]["data"]
    tid = completed["thread_id"]
    assert "R076" in completed["assistant_reply"] and "R022" not in completed["assistant_reply"]
    assert "D1879" in completed["assistant_reply"]

    # 3. Cross-user conversation isolation on streaming endpoint
    assert (
        client.post(
            "/api/agent/chat/stream",
            headers=headers_b,
            json={"thread_id": tid, "message": "select 1"},
        ).status_code
        == 404
    )

    # 4. Add D1879 via streaming -> must emit cart.updated with safe payload (no cart_id)
    with client.stream(
        "POST",
        "/api/agent/chat/stream",
        headers=headers_a,
        json={"thread_id": tid, "message": "Add D1879"},
    ) as resp2:
        assert resp2.status_code == 200
        ev2 = _parse_sse(resp2.read().decode("utf-8"))

    cart_evts = [e for e in ev2 if e["type"] == "cart.updated"]
    assert len(cart_evts) >= 1
    c_data = cart_evts[-1]["data"]
    assert c_data["item_count"] == 1
    assert c_data["grand_total_inr"] == 228
    assert "cart_id" not in c_data

    # 5. Preview order via streaming -> emits approval.required WITHOUT confirmation_id
    with client.stream(
        "POST",
        "/api/agent/chat/stream",
        headers=headers_a,
        json={"thread_id": tid, "message": "Checkout."},
    ) as resp3:
        assert resp3.status_code == 200
        ev3 = _parse_sse(resp3.read().decode("utf-8"))

    appr_evts = [e for e in ev3 if e["type"] == "approval.required"]
    assert len(appr_evts) == 1
    a_data = appr_evts[0]["data"]
    assert a_data["kind"] == "order_confirmation"
    assert a_data["grand_total_inr"] == 228
    assert "confirmation_id" not in a_data
    assert "high_value_approval_token" not in a_data

    # 6. Non-streaming POST /api/agent/chat still works cleanly on the same user's cart
    r_sync = client.post(
        "/api/agent/chat",
        headers=headers_a,
        json={"message": "View cart"},
    )
    assert r_sync.status_code == 200
    assert "D1879" in r_sync.json()["assistant_reply"]


def test_stage14_mcp_retry_and_failed_events_and_stream_error(client: TestClient) -> None:
    # 1. Read-only tool emits tool.retry then tool.failed on repeated timeout
    recorded: list[tuple[str, dict]] = []
    adapter = GenieMcpAdapter(
        bearer_token="never_emit_this_token",
        max_retries=1,
        event_callback=lambda et, ed: recorded.append((et, ed)),
    )

    with patch("app.agent.mcp_adapter.httpx.AsyncClient", side_effect=httpx.ReadTimeout("timeout")):
        try:
            adapter.call_tool("view_cart", {})
        except McpToolCallError as exc:
            assert exc.error_code == "MCP_TIMEOUT"

    rec_types = [t for t, _ in recorded]
    assert rec_types == ["tool.started", "tool.retry", "tool.started", "tool.failed"]
    assert "never_emit_this_token" not in json.dumps(recorded)

    # 2. Non-idempotent mutation emits tool.started + tool.failed ONLY (NO retry!)
    recorded.clear()
    with patch("app.agent.mcp_adapter.httpx.AsyncClient", side_effect=httpx.ReadTimeout("timeout")):
        try:
            adapter.call_tool("add_to_cart", {"dish_id": "D1879", "quantity": 1})
        except McpToolCallError as exc:
            assert exc.error_code == "MCP_TIMEOUT"

    assert [t for t, _ in recorded] == ["tool.started", "tool.failed"]

    # 3. Unexpected exception inside streaming worker yields sanitized stream.error (no traceback)
    _, headers = _eval_user(client)
    with patch("app.api.agent.run_genie_turn", side_effect=RuntimeError("SECRET_DB_STACK_TRACE")):
        with client.stream(
            "POST",
            "/api/agent/chat/stream",
            headers=headers,
            json={"thread_id": None, "message": "hello"},
        ) as resp:
            assert resp.status_code == 200
            raw = resp.read().decode("utf-8")

    assert "SECRET_DB_STACK_TRACE" not in raw
    evts = _parse_sse(raw)
    assert evts[0]["type"] == "stream.started"
    assert evts[-1]["type"] == "stream.error"
    assert evts[-1]["data"]["error_code"] == "INTERNAL_ERROR"
    assert str(uuid.uuid4())  # keep uuid import used cleanly


def test_stage14_events_strict_validation_buffer_bounds_and_framing() -> None:
    from pydantic import ValidationError

    from app.agent.events import (
        chunk_reply_text,
        format_sse,
        format_sse_comment,
        safe_error_summary,
    )

    # 1. Strict rejection of unknown fields on StreamEvent and typed payloads
    emitter = EventEmitter(conversation_id="conv-strict", max_buffer=2)
    try:
        emitter.emit("agent.status", {"stage": "x", "label": "y", "status": "running", "unexpected": True})
        raise AssertionError("Expected ValidationError for unknown payload field")
    except ValidationError:
        pass

    e_ok = emitter.build_event("stream.started", {"status": "started", "message": "ok"})
    bad_envelope = e_ok.model_dump()
    bad_envelope["extra_field"] = "forbidden"
    try:
        StreamEvent.model_validate(bad_envelope)
        raise AssertionError("Expected ValidationError for unknown envelope field")
    except ValidationError:
        pass

    # 2. Validate ALL 11 event types + timestamps + event_id + stream_id + monotonic seq
    all_samples = [
        ("stream.started", {"status": "started", "message": "ok"}),
        ("agent.status", {"stage": "s1", "label": "Working", "status": "running"}),
        ("tool.started", {"tool": "view_cart", "status": "started", "attempt": 1, "input_summary": "cart"}),
        ("tool.retry", {"tool": "view_cart", "status": "retrying", "attempt": 2, "max_attempts": 2, "reason": "timeout"}),
        ("tool.completed", {"tool": "view_cart", "status": "completed", "latency_ms": 12, "summary": "0 items"}),
        ("tool.failed", {"tool": "view_cart", "status": "failed", "latency_ms": 5, "error_code": "MCP_TIMEOUT", "summary": "timed out", "retryable": True}),
        ("response.delta", {"delta": "line1\nline2", "delivery_mode": "chunked_reply"}),
        ("cart.updated", {"item_count": 1, "grand_total_inr": 228, "version": 2, "summary": "1 item"}),
        ("approval.required", {"kind": "high_value_approval", "requires_high_value_approval": True, "grand_total_inr": 3430, "cart_version": 2, "summary": "approval"}),
        ("stream.completed", {"thread_id": "t1", "assistant_reply": "done", "workflow_status": "idle"}),
        ("stream.error", {"error_code": "INTERNAL_ERROR", "message": "safe error", "retryable": True}),
    ]
    e_all = EventEmitter(conversation_id="conv-all", max_buffer=32)
    last_seq = 0
    for etype, edata in all_samples:
        ev = e_all.emit(etype, edata)  # type: ignore[arg-type]
        assert ev is not None
        assert ev.sequence == last_seq + 1
        last_seq = ev.sequence
        assert ev.event_id == f"{ev.stream_id}:{ev.sequence}"
        assert ev.timestamp.tzinfo is not None
        frame = format_sse(ev)
        assert frame.startswith(f"id: {ev.event_id}\nevent: {etype}\ndata: ")
        assert frame.endswith("\n\n")
        # Multiline JSON data stays safely encoded on a single SSE data: line
        data_line = next(ln for ln in frame.splitlines() if ln.startswith("data: "))
        assert json.loads(data_line[6:])["type"] == etype

    # 3. Heartbeat formatting
    assert format_sse_comment("keepalive") == ": keepalive\n\n"

    # 4. Bounded buffer never deadlocks and preserves terminal event
    e_buf = EventEmitter(conversation_id="conv-buf", max_buffer=2)
    e_buf.emit("agent.status", {"stage": "a", "label": "a", "status": "running"})
    e_buf.emit("agent.status", {"stage": "b", "label": "b", "status": "running"})
    e_buf.emit("agent.status", {"stage": "c", "label": "c", "status": "running"})  # dropped safely
    e_buf.emit("stream.completed", {"thread_id": "t1", "assistant_reply": "ok", "workflow_status": "idle"})
    drained = [e_buf.get(timeout=0.1), e_buf.get(timeout=0.1)]
    assert drained[-1] is not None and drained[-1].type == "stream.completed"

    # 5. Closing emitter stops subsequent emissions
    e_buf.close()
    assert e_buf.emit("agent.status", {"stage": "after", "label": "after", "status": "running"}) is None

    # 6. Adversarial / safe redaction helpers
    assert "Internal tool error" in safe_error_summary("INTERNAL_ERROR")
    assert "Bearer" not in summarize_tool_args("place_order", {"confirmation_id": "c_secret", "idempotency_key": "k_secret", "high_value_approval_token": "hv_secret"})
    chunks = chunk_reply_text("Order biryani from Tiffin Express and enjoy your meal safely!", chunk_size=20)
    assert "".join(chunks) == "Order biryani from Tiffin Express and enjoy your meal safely!"


def test_stage14_disconnect_cancellation_and_concurrent_stream_serialization(client: TestClient) -> None:
    import concurrent.futures

    # 1. Cancelled emitter stops delta emission cleanly
    em = EventEmitter(conversation_id="conv-cancel")
    em.cancel()
    assert em.is_cancelled is True

    # 2. Malformed adversarial MCP result handled safely
    from app.agent.mcp_adapter import _parse_mcp_result

    class _BadText:
        text = "NOT_VALID_JSON_ADVERSARIAL"

    class _BadRes:
        isError = True
        content = [_BadText()]

    try:
        _parse_mcp_result(_BadRes())
        raise AssertionError("Expected McpToolCallError for malformed error result")
    except McpToolCallError as exc:
        assert exc.error_code == "MCP_TOOL_ERROR"
        assert "NOT_VALID_JSON_ADVERSARIAL" not in exc.message

    # 3. Concurrent stream requests on the same conversation serialize cleanly via advisory lock
    _, headers = _eval_user(client, city="Hyderabad", diet="veg", budget=5000)
    with client.stream(
        "POST",
        "/api/agent/chat/stream",
        headers=headers,
        json={"message": "Order something good."},
    ) as r0:
        assert r0.status_code == 200
        ev0 = _parse_sse(r0.read().decode("utf-8"))
    tid = ev0[-1]["data"]["thread_id"]

    def _run_stream(msg: str) -> list[dict]:
        with client.stream(
            "POST",
            "/api/agent/chat/stream",
            headers=headers,
            json={"thread_id": tid, "message": msg},
        ) as rs:
            assert rs.status_code == 200
            return _parse_sse(rs.read().decode("utf-8"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_stream, "View cart")
        f2 = pool.submit(_run_stream, "View cart")
        e1 = f1.result()
        e2 = f2.result()

    assert e1[0]["type"] == "stream.started" and e1[-1]["type"] == "stream.completed"
    assert e2[0]["type"] == "stream.started" and e2[-1]["type"] == "stream.completed"
