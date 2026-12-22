"""Strict Pydantic v2 schemas for the Stage 12 Genie Agent Conversation API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=2000)
    high_value_approval_token: str | None = Field(default=None, min_length=16, max_length=256)


class AgentChatResponse(BaseModel):
    thread_id: uuid.UUID
    assistant_reply: str
    workflow_status: str
    interrupted: bool = False
    pending_preview: dict[str, Any] | None = None
    requires_high_value_approval: bool = False
    current_order: dict[str, Any] | None = None
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class ConversationSummaryResponse(BaseModel):
    thread_id: uuid.UUID
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageItemResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    tool_calls_json: Any | None = None
    created_at: datetime


class ConversationDetailResponse(ConversationSummaryResponse):
    messages: list[MessageItemResponse]
