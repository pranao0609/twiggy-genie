"""Versioned SSE event contract, bounded emitter, and safe redaction helpers (Stage 14 — G1).

Security invariants:
- NEVER emit Bearer tokens, API keys, passwords, confirmation IDs, high-value approval
  tokens, raw addresses, full user profiles, raw DB rows, private prompts, or tracebacks.
- Every event carries a stable event_id, stream_id, monotonic sequence, UTC timestamp,
  schema_version, event type, and strictly validated payload dictionary.
"""

from __future__ import annotations

import json
import queue
import threading
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

StreamEventType = Literal[
    "stream.started",
    "agent.status",
    "tool.started",
    "tool.completed",
    "tool.failed",
    "tool.retry",
    "response.delta",
    "cart.updated",
    "approval.required",
    "stream.completed",
    "stream.error",
]


class StreamStartedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["started"] = "started"
    message: str = "Connected to Genie stream"


class AgentStatusData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=160)
    status: Literal["running", "completed"] = "running"


class ToolStartedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1, max_length=64)
    status: Literal["started"] = "started"
    attempt: int = Field(ge=1, le=10)
    input_summary: str = Field(max_length=200)


class ToolCompletedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1, max_length=64)
    status: Literal["completed"] = "completed"
    latency_ms: int = Field(ge=0)
    summary: str = Field(max_length=240)


class ToolFailedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1, max_length=64)
    status: Literal["failed"] = "failed"
    latency_ms: int = Field(ge=0)
    error_code: str = Field(max_length=64)
    summary: str = Field(max_length=240)
    retryable: bool = False


class ToolRetryData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1, max_length=64)
    status: Literal["retrying"] = "retrying"
    attempt: int = Field(ge=1, le=10)
    max_attempts: int = Field(ge=1, le=10)
    reason: str = Field(max_length=160)


class ResponseDeltaData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delta: str
    delivery_mode: Literal["chunked_reply", "live_token"] = "chunked_reply"


class CartUpdatedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_count: int = Field(ge=0)
    grand_total_inr: int = Field(ge=0)
    version: int = Field(ge=1)
    summary: str = Field(max_length=200)


class ApprovalRequiredData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["order_confirmation", "high_value_approval"]
    requires_high_value_approval: bool
    grand_total_inr: int = Field(ge=0)
    cart_version: int = Field(ge=1)
    summary: str = Field(max_length=240)


class StreamCompletedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: str
    assistant_reply: str
    workflow_status: str
    interrupted: bool = False
    pending_preview: dict[str, Any] | None = None
    requires_high_value_approval: bool = False
    current_order: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


class StreamErrorData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_code: str = Field(max_length=64)
    message: str = Field(max_length=240)
    retryable: bool = False


_PAYLOAD_VALIDATORS: dict[str, type[BaseModel]] = {
    "stream.started": StreamStartedData,
    "agent.status": AgentStatusData,
    "tool.started": ToolStartedData,
    "tool.completed": ToolCompletedData,
    "tool.failed": ToolFailedData,
    "tool.retry": ToolRetryData,
    "response.delta": ResponseDeltaData,
    "cart.updated": CartUpdatedData,
    "approval.required": ApprovalRequiredData,
    "stream.completed": StreamCompletedData,
    "stream.error": StreamErrorData,
}


class StreamEvent(BaseModel):
    """Canonical versioned SSE event envelope."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=128)
    stream_id: str = Field(min_length=1, max_length=64)
    conversation_id: str | None = None
    sequence: int = Field(ge=1)
    timestamp: datetime
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    type: StreamEventType
    data: dict[str, Any]


def format_sse(event: StreamEvent) -> str:
    """Serialize a validated StreamEvent into a standard SSE wire frame."""
    payload = event.model_dump_json()
    return f"id: {event.event_id}\nevent: {event.type}\ndata: {payload}\n\n"


def format_sse_comment(text: str = "keepalive") -> str:
    return f": {text}\n\n"


class EventEmitter:
    """Thread-safe bounded SSE event emitter with strictly monotonic sequence numbers."""

    def __init__(
        self,
        *,
        stream_id: str | None = None,
        conversation_id: str | None = None,
        max_buffer: int = 256,
    ) -> None:
        self.stream_id = stream_id or f"str_{uuid.uuid4().hex[:12]}"
        self.conversation_id = conversation_id
        self._seq = 0
        self._lock = threading.Lock()
        self._queue: queue.Queue[StreamEvent | None] = queue.Queue(maxsize=max_buffer)
        self._cancelled = threading.Event()
        self._closed = False

    def cancel(self) -> None:
        self._cancelled.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()

    def set_conversation_id(self, conversation_id: str) -> None:
        with self._lock:
            self.conversation_id = conversation_id

    def build_event(self, event_type: StreamEventType, data: dict[str, Any]) -> StreamEvent:
        validator = _PAYLOAD_VALIDATORS[event_type]
        validated = validator.model_validate(data).model_dump()
        with self._lock:
            self._seq += 1
            seq = self._seq
            conv_id = self.conversation_id
        return StreamEvent(
            event_id=f"{self.stream_id}:{seq}",
            stream_id=self.stream_id,
            conversation_id=conv_id,
            sequence=seq,
            timestamp=datetime.now(UTC),
            type=event_type,
            data=validated,
        )

    def emit(self, event_type: StreamEventType, data: dict[str, Any]) -> StreamEvent | None:
        """Validate and enqueue an event without blocking indefinitely if client is slow."""
        if self._closed:
            return None
        event = self.build_event(event_type, data)
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            # Drop non-terminal intermediate events if buffer is saturated so producer never deadlocks.
            if event_type in ("stream.completed", "stream.error"):
                try:
                    self._queue.get_nowait()
                    self._queue.put_nowait(event)
                except queue.Empty:
                    pass
        return event

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(None)
            except queue.Empty:
                pass

    def get(self, timeout: float = 0.5) -> StreamEvent | None:
        return self._queue.get(timeout=timeout)


def summarize_tool_args(tool_name: str, args: dict[str, Any]) -> str:
    """Produce a safe, redacted summary of MCP tool inputs (never emits secrets or tokens)."""
    if tool_name == "search_restaurants":
        parts = []
        if args.get("query"):
            parts.append(f"query='{str(args['query'])[:40]}'")
        if args.get("city"):
            parts.append(f"city='{str(args['city'])[:32]}'")
        if args.get("cuisine"):
            parts.append(f"cuisine='{str(args['cuisine'])[:32]}'")
        if args.get("max_price_inr"):
            parts.append(f"max=Rs.{args['max_price_inr']}")
        if args.get("spice_max") is not None:
            parts.append(f"spice<={args['spice_max']}")
        return ", ".join(parts) or "open restaurants"
    if tool_name == "get_menu":
        parts = [f"restaurant={args.get('restaurant_id', '')}"]
        if args.get("max_price_inr"):
            parts.append(f"max=Rs.{args['max_price_inr']}")
        if args.get("spice_max") is not None:
            parts.append(f"spice<={args['spice_max']}")
        return ", ".join(parts)
    if tool_name == "add_to_cart":
        return f"dish={args.get('dish_id', '')}, qty={args.get('quantity', 1)}"
    if tool_name == "view_cart":
        return "reading current cart"
    if tool_name == "preview_order":
        if args.get("explicit_max_budget_inr"):
            return f"max_budget=Rs.{args['explicit_max_budget_inr']}"
        return "authoritative order preview"
    if tool_name == "place_order":
        # Explicitly NEVER emit confirmation_id, idempotency_key, or high_value_approval_token!
        hv = "with high-value approval" if args.get("high_value_approval_token") else "standard confirmation"
        return f"placing order ({hv})"
    if tool_name == "track_order":
        oid = str(args.get("order_id") or "")
        return f"order={oid[:8]}..." if len(oid) > 8 else "tracking order"
    if tool_name == "cancel_order":
        oid = str(args.get("order_id") or "")
        return f"order={oid[:8]}..." if len(oid) > 8 else "cancelling order"
    return "tool call"


def summarize_tool_result(tool_name: str, data: dict[str, Any]) -> str:
    """Produce a safe, concise summary of MCP tool outputs."""
    if tool_name == "search_restaurants":
        count = len(data.get("items") or [])
        return f"Found {count} matching restaurant{'s' if count != 1 else ''}"
    if tool_name == "get_menu":
        count = len(data.get("dishes") or [])
        return f"Loaded {count} dish{'es' if count != 1 else ''}"
    if tool_name in ("add_to_cart", "view_cart"):
        items = data.get("items") or []
        qty = sum(int(i.get("quantity") or 0) for i in items)
        total = int(data.get("grand_total_inr") or 0)
        return f"{qty} item{'s' if qty != 1 else ''} · Rs. {total}"
    if tool_name == "preview_order":
        total = int(data.get("grand_total_inr") or 0)
        eta = data.get("eta_minutes")
        return f"Preview ready · Rs. {total} (ETA {eta} min)" if eta else f"Preview ready · Rs. {total}"
    if tool_name in ("place_order", "track_order", "cancel_order"):
        status = str(data.get("status") or "UPDATED")
        total = int(data.get("grand_total_inr") or 0)
        return f"Status: {status} · Rs. {total}" if total else f"Status: {status}"
    return "Completed"


_SAFE_ERROR_SUMMARIES: dict[str, str] = {
    "UNAUTHORIZED": "Authentication required",
    "DIETARY_VIOLATION": "Blocked by dietary policy",
    "ALLERGEN_VIOLATION": "Blocked by allergen safety policy",
    "UNCERTAIN_ALLERGEN_ACK_REQUIRED": "Unverified allergen metadata blocked",
    "HIGH_VALUE_APPROVAL_REQUIRED": "Additional approval required above Rs. 2,000",
    "CONFIRMATION_REQUIRED": "Explicit confirmation required",
    "CONFIRMATION_INVALID": "Confirmation is invalid or expired",
    "RESTAURANT_CLOSED": "Restaurant is currently closed",
    "CART_EMPTY": "Cart is empty",
    "MCP_TIMEOUT": "Ordering service timed out",
    "MCP_UNAVAILABLE": "Ordering service unavailable",
    "INTERNAL_ERROR": "Internal tool error",
}


def safe_error_summary(error_code: str) -> str:
    return _SAFE_ERROR_SUMMARIES.get(error_code, f"Tool error ({error_code[:32]})")


def chunk_reply_text(text: str, *, chunk_size: int = 48) -> list[str]:
    """Split a completed assistant reply into clean word-safe chunks for SSE delivery."""
    if not text:
        return []
    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= chunk_size:
            chunks.append(remaining)
            break
        split_at = remaining.rfind(" ", 0, chunk_size)
        if split_at <= 0:
            split_at = chunk_size
        else:
            split_at += 1
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:]
    return chunks


def serialize_event_summary(event: StreamEvent) -> str:
    """Compact JSON string for logging (never includes sensitive payloads)."""
    return json.dumps(
        {
            "event_id": event.event_id,
            "stream_id": event.stream_id,
            "sequence": event.sequence,
            "type": event.type,
        }
    )
