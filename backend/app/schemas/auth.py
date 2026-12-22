"""Auth and exact evaluation-token Pydantic v2 schemas."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.constants import ProfileDiet, normalize_city


def _normalize_allergens(value: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in value:
        cleaned = item.strip().lower()
        if not cleaned:
            raise ValueError("Allergen entries must not be empty.")
        if cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


class SignupAddressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=64)
    street_line: str = Field(min_length=1, max_length=500)
    city: str = Field(min_length=1, max_length=64)
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        canonical = normalize_city(value)
        if canonical is None:
            raise ValueError(f"Unsupported city: {value!r}")
        return canonical


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)
    diet: ProfileDiet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=64)
    budget_inr: int | None = Field(default=None, gt=0)
    address: SignupAddressInput | None = None

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        canonical = normalize_city(value)
        if canonical is None:
            raise ValueError(f"Unsupported city: {value!r}")
        return canonical

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str]) -> list[str]:
        return _normalize_allergens(value)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    """Exact contract for POST /api/eval/token."""

    model_config = ConfigDict(extra="forbid")
    diet: ProfileDiet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=64)
    budget: float | int | None = Field(default=None, gt=0)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        canonical = normalize_city(value)
        if canonical is None:
            raise ValueError(f"Unsupported city: {value!r}")
        return canonical

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str]) -> list[str]:
        return _normalize_allergens(value)


class EvalTokenResponse(BaseModel):
    """Exact response shape for POST /api/eval/token."""

    model_config = ConfigDict(extra="forbid")
    token: str


class AuthProfileSummary(BaseModel):
    """Typed profile summary returned inside AuthUserSummary."""

    diet: ProfileDiet
    allergens: list[str]
    city: str
    budget_inr: int | None
    default_address_id: uuid.UUID | None


class AuthUserSummary(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    is_eval_user: bool
    profile: AuthProfileSummary


class AuthTokenResponse(BaseModel):
    token: str
    user: AuthUserSummary
