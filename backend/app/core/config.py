"""Environment-based application settings with strict validation."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="Twiggy Genie API")
    log_level: str = Field(default="INFO")

    database_url: str = Field(
        ...,
        description="SQLAlchemy PostgreSQL connection URI (postgresql+psycopg://...)",
    )
    jwt_secret_key: str = Field(
        ...,
        min_length=32,
        description="Secret key (>=32 chars) used to sign JWT access tokens.",
    )
    jwt_algorithm: str = Field(default="HS256")
    jwt_access_token_expire_minutes: int = Field(default=1440, ge=1, le=43200)

    allowed_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000")

    delivery_fee_inr: int = Field(default=0, ge=0)
    tax_rate_bps: int = Field(default=0, ge=0, le=5000)
    enforce_open_hours_clock: bool = Field(default=False)

    # Stage 9 confirmation & order lifecycle simulator settings
    confirmation_ttl_minutes: int = Field(default=10, ge=1, le=120)
    simulator_placed_to_accepted_seconds: int = Field(default=20, ge=1, le=3600)
    simulator_accepted_to_preparing_seconds: int = Field(default=30, ge=1, le=3600)
    simulator_preparing_to_out_for_delivery_seconds: int = Field(default=30, ge=1, le=3600)
    simulator_out_for_delivery_to_delivered_seconds: int = Field(default=30, ge=1, le=3600)
    simulator_batch_limit: int = Field(default=50, ge=1, le=500)
    mcp_allowed_hosts: str = Field(default="localhost,localhost:*,127.0.0.1,127.0.0.1:*,testserver")

    @property
    def mcp_allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    # Stage 12 LangGraph Genie Agent settings (backend only)
    llm_provider: str = Field(default="groq")
    llm_model: str = Field(default="openai/gpt-oss-120b")
    groq_fallback_model: str = "openai/gpt-oss-20b"
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = "gemini-3.1-flash-lite"
    groq_api_key: str | None = Field(default=None)
    llm_base_url: str = Field(default="https://api.groq.com/openai/v1")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    agent_max_context_messages: int = Field(default=20, ge=1, le=100)
    mcp_endpoint_url: str = Field(default="http://127.0.0.1:8000/mcp/")
    mcp_request_timeout_seconds: float = Field(default=15.0, ge=1.0, le=120.0)

    # Multi-worker safe PostgreSQL rate limiting for public auth/eval endpoints
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_signup_per_min: int = Field(default=20, ge=1, le=10000)
    rate_limit_login_per_min: int = Field(default=30, ge=1, le=10000)
    rate_limit_eval_token_per_min: int = Field(default=60, ge=1, le=10000)
    max_eval_users: int = Field(default=10000, ge=1)

    @field_validator("database_url")
    @classmethod
    def validate_postgres_url(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgresql+psycopg://", "postgresql+psycopg2://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL.")
        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        allowed = {"HS256", "HS384", "HS512"}
        if value not in allowed:
            raise ValueError(f"JWT_ALGORITHM must be one of {sorted(allowed)}.")
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Load and cache validated application settings."""
    return Settings()  # type: ignore[call-arg]
