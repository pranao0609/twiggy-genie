"""Safe structured error mapping for MCP tool responses."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import AppError

_RETRYABLE_CODES: frozenset[str] = frozenset(
    {
        "CART_VERSION_CONFLICT",
        "INTERNAL_ERROR",
    }
)


class FieldErrorItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    reason: str


class McpErrorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_code: str
    message: str
    retryable: bool = False
    field_errors: list[FieldErrorItem] = Field(default_factory=list)


def map_app_error(exc: AppError) -> McpErrorPayload:
    return McpErrorPayload(
        error_code=exc.code,
        message=exc.message,
        retryable=exc.code in _RETRYABLE_CODES,
        field_errors=[],
    )


def map_unexpected_error() -> McpErrorPayload:
    return McpErrorPayload(
        error_code="INTERNAL_ERROR",
        message="An unexpected internal error occurred while executing the tool.",
        retryable=True,
        field_errors=[],
    )
