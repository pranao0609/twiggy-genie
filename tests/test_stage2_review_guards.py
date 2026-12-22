"""Regression tests for test-DB isolation guardrails and DB-backed rate limiting."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import validate_test_database_url


@pytest.mark.parametrize(
    "bad_url,app_url",
    [
        ("postgresql+psycopg://postgres:postgres@127.0.0.1:5432/twiggy_genie", None),
        ("postgresql+psycopg://postgres:postgres@127.0.0.1:5432/twiggy_genie_prod", None),
        ("postgresql+psycopg://postgres:postgres@127.0.0.1:5432/production_test", None),
        ("postgresql+psycopg://postgres:postgres@127.0.0.1:5432/analytics", None),
        (
            "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/shared_test",
            "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/shared_test",
        ),
        ("sqlite:///./local.db", None),
    ],
)
def test_validate_test_database_url_rejects_unsafe_urls(bad_url: str, app_url: str | None) -> None:
    with pytest.raises(RuntimeError):
        validate_test_database_url(bad_url, app_url)


def test_validate_test_database_url_accepts_dedicated_test_db() -> None:
    ok = validate_test_database_url(
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/twiggy_genie_test",
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/twiggy_genie",
    )
    assert ok.endswith("/twiggy_genie_test")


def test_eval_token_rate_limit_enforced_via_postgres(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_EVAL_TOKEN_PER_MIN", "2")
    get_settings.cache_clear()
    try:
        payload = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}
        assert client.post("/api/eval/token", json=payload).status_code == 200
        assert client.post("/api/eval/token", json=payload).status_code == 200
        blocked = client.post("/api/eval/token", json=payload)
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in blocked.headers
    finally:
        get_settings.cache_clear()


def test_eval_token_user_cap_enforced(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("MAX_EVAL_USERS", "1")
    get_settings.cache_clear()
    try:
        payload = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}
        assert client.post("/api/eval/token", json=payload).status_code == 200
        capped = client.post("/api/eval/token", json=payload)
        assert capped.status_code == 429
        assert capped.json()["error"]["code"] == "RATE_LIMITED"
    finally:
        get_settings.cache_clear()
