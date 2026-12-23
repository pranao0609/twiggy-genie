"""Authenticated REST API for the Stage 12 LangGraph Genie Agent.

Endpoints:
- POST /api/agent/chat
- GET  /api/agent/conversations
- GET  /api/agent/conversations/{thread_id}
- DELETE /api/agent/conversations/{thread_id}

Security:
- Strictly authenticated via Bearer JWT.
- Conversation ownership enforced by user.id (404 on another user's thread_id).
- Raw Bearer tokens and high_value_approval_token are NEVER persisted in messages/DB.
"""

from __future__ import annotations

import hashlib
import queue
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.agent.events import EventEmitter, chunk_reply_text, format_sse, format_sse_comment
from app.agent.graph import build_genie_graph, run_genie_turn
from app.agent.mcp_adapter import GenieMcpAdapter
from app.auth.dependencies import get_current_auth
from app.core.config import get_settings
from app.core.constants import MessageRole
from app.core.errors import AppError
from app.db.models import Conversation, Message, User
from app.db.session import get_db
from app.schemas.agent import (
    AgentChatRequest,
    AgentChatResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
    MessageItemResponse,
)

router = APIRouter(prefix="/api/agent", tags=["agent"])

_checkpointer = MemorySaver()
_graph = build_genie_graph(checkpointer=_checkpointer)


def _extract_raw_bearer(request: Request) -> str:
    header = request.headers.get("Authorization") or ""
    parts = header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AppError("UNAUTHORIZED", "Missing or invalid Authorization Bearer token.", status_code=401)
    return parts[1].strip()


def _sanitize_state_for_persistence(state: dict) -> dict:
    """Strip any transient secrets before saving state metadata in PostgreSQL."""
    safe_keys = (
        "workflow_status",
        "pending_confirmation_id",
        "pending_preview",
        "pending_approval_state",
        "restaurant_candidates",
        "menu_candidates",
        "pending_dish_query",
        "pending_quantity",
        "pending_max_price_inr",
        "pending_spice_max",
        "selected_dishes",
        "selected_restaurant",
        "cart_version",
        "current_order",
        "tool_trace",
    )
    return {k: state.get(k) for k in safe_keys if state.get(k) is not None}


def _advisory_lock_key(conv_id: uuid.UUID) -> int:
    return int.from_bytes(hashlib.sha256(conv_id.bytes).digest()[:8], "big", signed=True)


@contextmanager
def _conversation_turn_lock(db: Session, conv_id: uuid.UUID):
    """Hold a session-level PostgreSQL advisory lock across an entire agent turn.

    Uses a dedicated connection outside any ORM transaction so external MCP HTTP
    calls never keep a row-lock transaction open, while unrelated conversations
    proceed concurrently.
    """
    key = _advisory_lock_key(conv_id)
    with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as lock_conn:
        lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": key})
        try:
            yield
        finally:
            try:
                lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
            except Exception:
                pass


def _load_latest_state(db: Session, conv_id: uuid.UUID) -> dict:
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conv_id, Message.role == MessageRole.ASSISTANT)
        .order_by(Message.created_at.desc())
        .limit(1)
    ).all()
    if rows and isinstance(rows[0].tool_calls_json, dict):
        return rows[0].tool_calls_json
    return {}


@router.post("/chat", response_model=AgentChatResponse)
def post_agent_chat(
    payload: AgentChatRequest,
    request: Request,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AgentChatResponse:
    user, _ = auth
    raw_token = _extract_raw_bearer(request)
    settings = get_settings()

    if payload.thread_id is not None:
        conv = db.scalar(
            select(Conversation).where(Conversation.id == payload.thread_id, Conversation.user_id == user.id)
        )
        if conv is None:
            raise AppError("CONVERSATION_NOT_FOUND", "Conversation not found.", status_code=404)
    else:
        conv = Conversation(
            user_id=user.id,
            title=payload.message[:80],
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

    conv_id = conv.id
    with _conversation_turn_lock(db, conv_id):
        prior_state = _load_latest_state(db, conv_id)
        db.add(
            Message(
                conversation_id=conv_id,
                role=MessageRole.USER,
                content=payload.message,
            )
        )
        db.commit()

        # Check if this thread has an active LangGraph interrupt waiting for resume
        config = {"configurable": {"thread_id": str(conv_id)}}
        snapshot = _graph.get_state(config)
        has_interrupt = bool(getattr(snapshot, "next", ()))

        mcp = GenieMcpAdapter(
            bearer_token=raw_token,
            endpoint_url=settings.mcp_endpoint_url,
            asgi_app=request.app,
            timeout_seconds=settings.mcp_request_timeout_seconds,
            max_retries=1,
        )

        outcome = run_genie_turn(
            graph=_graph,
            thread_id=str(conv_id),
            user=user,
            db=db,
            mcp=mcp,
            message=payload.message,
            resume=has_interrupt,
            prior_state=prior_state,
            high_value_approval_token=payload.high_value_approval_token,
        )
        state = outcome["state"]
        safe_meta = _sanitize_state_for_persistence(state)

        db.add(
            Message(
                conversation_id=conv_id,
                role=MessageRole.ASSISTANT,
                content=outcome["assistant_reply"],
                tool_calls_json=safe_meta,
            )
        )
        conv_row = db.get(Conversation, conv_id)
        if conv_row is not None:
            conv_row.updated_at = datetime.now(UTC)
        db.commit()

    pending_preview = state.get("pending_preview")
    needs_hv = bool(pending_preview and pending_preview.get("requires_high_value_approval"))
    return AgentChatResponse(
        thread_id=conv.id,
        assistant_reply=outcome["assistant_reply"],
        workflow_status=state.get("workflow_status") or "idle",
        interrupted=bool(outcome["interrupted"]),
        pending_preview=pending_preview,
        requires_high_value_approval=needs_hv,
        current_order=state.get("current_order"),
        tool_trace=list(state.get("tool_trace") or []),
        error=state.get("error"),
    )


@router.post("/chat/stream")
def post_agent_chat_stream(
    payload: AgentChatRequest,
    request: Request,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Authenticated SSE streaming endpoint sharing the exact same LangGraph + MCP execution path."""
    user, _ = auth
    raw_token = _extract_raw_bearer(request)
    settings = get_settings()

    # Validate ownership or create conversation BEFORE starting the SSE stream
    if payload.thread_id is not None:
        conv = db.scalar(
            select(Conversation).where(Conversation.id == payload.thread_id, Conversation.user_id == user.id)
        )
        if conv is None:
            raise AppError("CONVERSATION_NOT_FOUND", "Conversation not found.", status_code=404)
    else:
        conv = Conversation(
            user_id=user.id,
            title=payload.message[:80],
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

    conv_id = conv.id
    user_id = user.id
    bind = db.get_bind()
    asgi_app = request.app
    emitter = EventEmitter(conversation_id=str(conv_id), max_buffer=256)

    def _worker() -> None:
        session_factory = sessionmaker(bind=bind, expire_on_commit=False)
        try:
            with session_factory() as wdb:
                worker_user = wdb.get(User, user_id)
                if worker_user is None:
                    emitter.emit(
                        "stream.error",
                        {
                            "error_code": "UNAUTHORIZED",
                            "message": "Authenticated user not found.",
                            "retryable": False,
                        },
                    )
                    return

                with _conversation_turn_lock(wdb, conv_id):
                    prior_state = _load_latest_state(wdb, conv_id)
                    wdb.add(
                        Message(
                            conversation_id=conv_id,
                            role=MessageRole.USER,
                            content=payload.message,
                        )
                    )
                    wdb.commit()

                    config = {"configurable": {"thread_id": str(conv_id)}}
                    snapshot = _graph.get_state(config)
                    has_interrupt = bool(getattr(snapshot, "next", ()))

                    mcp = GenieMcpAdapter(
                        bearer_token=raw_token,
                        endpoint_url=settings.mcp_endpoint_url,
                        asgi_app=asgi_app,
                        timeout_seconds=settings.mcp_request_timeout_seconds,
                        max_retries=1,
                        event_callback=lambda etype, edata: emitter.emit(etype, edata),  # type: ignore[arg-type]
                    )

                    outcome = run_genie_turn(
                        graph=_graph,
                        thread_id=str(conv_id),
                        user=worker_user,
                        db=wdb,
                        mcp=mcp,
                        message=payload.message,
                        resume=has_interrupt,
                        prior_state=prior_state,
                        high_value_approval_token=payload.high_value_approval_token,
                        event_emitter=emitter,
                    )
                    state = outcome["state"]
                    safe_meta = _sanitize_state_for_persistence(state)

                    wdb.add(
                        Message(
                            conversation_id=conv_id,
                            role=MessageRole.ASSISTANT,
                            content=outcome["assistant_reply"],
                            tool_calls_json=safe_meta,
                        )
                    )
                    conv_row = wdb.get(Conversation, conv_id)
                    if conv_row is not None:
                        conv_row.updated_at = datetime.now(UTC)
                    wdb.commit()

                if not emitter.is_cancelled:
                    emitter.emit(
                        "agent.status",
                        {"stage": "prepare_response", "label": "Preparing your response", "status": "completed"},
                    )
                    for chunk in chunk_reply_text(outcome["assistant_reply"]):
                        if emitter.is_cancelled:
                            break
                        emitter.emit(
                            "response.delta",
                            {"delta": chunk, "delivery_mode": "chunked_reply"},
                        )

                    pending_preview = state.get("pending_preview")
                    needs_hv = bool(pending_preview and pending_preview.get("requires_high_value_approval"))
                    emitter.emit(
                        "stream.completed",
                        {
                            "thread_id": str(conv_id),
                            "assistant_reply": outcome["assistant_reply"],
                            "workflow_status": state.get("workflow_status") or "idle",
                            "interrupted": bool(outcome["interrupted"]),
                            "pending_preview": pending_preview,
                            "requires_high_value_approval": needs_hv,
                            "current_order": state.get("current_order"),
                            "error": state.get("error"),
                        },
                    )
        except AppError as exc:
            emitter.emit(
                "stream.error",
                {
                    "error_code": exc.code,
                    "message": exc.message[:200],
                    "retryable": False,
                },
            )
        except Exception:
            # Never leak raw exception messages or stack traces over SSE
            emitter.emit(
                "stream.error",
                {
                    "error_code": "INTERNAL_ERROR",
                    "message": "Unable to complete Genie request. Please try again.",
                    "retryable": True,
                },
            )
        finally:
            emitter.close()

    async def _event_generator():
        started = emitter.build_event(
            "stream.started",
            {"status": "started", "message": "Connected to Genie stream"},
        )
        yield format_sse(started)

        worker = threading.Thread(target=_worker, name=f"genie-sse-{conv_id.hex[:8]}", daemon=True)
        worker.start()

        import asyncio

        idle_ticks = 0
        try:
            while True:
                if await request.is_disconnected():
                    emitter.cancel()
                    break
                try:
                    evt = await asyncio.to_thread(emitter.get, 0.25)
                except queue.Empty:
                    idle_ticks += 1
                    if idle_ticks >= 40:  # ~10s keepalive heartbeat
                        idle_ticks = 0
                        yield format_sse_comment("keepalive")
                    continue
                idle_ticks = 0
                if evt is None:
                    break
                yield format_sse(evt)
                if evt.type in ("stream.completed", "stream.error"):
                    break
        finally:
            emitter.cancel()

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def get_conversations(
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> list[ConversationSummaryResponse]:
    user, _ = auth
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [
        ConversationSummaryResponse(
            thread_id=c.id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in rows
    ]


@router.get("/conversations/{thread_id}", response_model=ConversationDetailResponse)
def get_conversation_detail(
    thread_id: uuid.UUID,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    user, _ = auth
    conv = db.scalar(select(Conversation).where(Conversation.id == thread_id, Conversation.user_id == user.id))
    if conv is None:
        raise AppError("CONVERSATION_NOT_FOUND", "Conversation not found.", status_code=404)
    msgs = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc())
    ).all()
    return ConversationDetailResponse(
        thread_id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            MessageItemResponse(
                id=m.id,
                role=m.role.value,
                content=m.content,
                tool_calls_json=m.tool_calls_json,
                created_at=m.created_at,
            )
            for m in msgs
        ],
    )


@router.delete("/conversations/{thread_id}", status_code=204)
def delete_conversation(
    thread_id: uuid.UUID,
    auth: tuple[User, dict] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> Response:
    user, _ = auth
    conv = db.scalar(select(Conversation).where(Conversation.id == thread_id, Conversation.user_id == user.id))
    if conv is None:
        raise AppError("CONVERSATION_NOT_FOUND", "Conversation not found.", status_code=404)
    db.delete(conv)
    db.commit()
    return Response(status_code=204)
