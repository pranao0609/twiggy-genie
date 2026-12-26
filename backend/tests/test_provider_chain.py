import json

import httpx
import pytest

from app.agent.intents import extract_intent_with_provider


@pytest.mark.parametrize("winner", ["llm:groq", "llm:groq:secondary", "llm:gemini", "deterministic_fallback"])
def test_provider_chain(monkeypatch, winner):
    calls = []
    content = json.dumps({"intent": "view_cart", "confidence": 0.95})

    def send(self, request, **kwargs):
        body = json.loads(request.content)
        if request.url.host == "api.groq.com":
            calls.append(body["model"])
            assert request.headers["authorization"] == "Bearer test-groq"
            assert "x-goog-api-key" not in request.headers
            if winner == "llm:groq" or (winner == "llm:groq:secondary" and len(calls) == 2):
                payload = {"choices": [{"message": {"content": content}}]}
            elif len(calls) == 1:
                return httpx.Response(429, request=request)
            else:
                payload = {"choices": [{"message": {"content": "{}"}}]}
        else:
            assert request.url.host == "generativelanguage.googleapis.com"
            assert request.headers["x-goog-api-key"] == "test-google"
            assert "authorization" not in request.headers
            assert "test-google" not in str(request.url)
            assert body["generationConfig"]["responseMimeType"] == "application/json"
            calls.append("google")
            if winner == "deterministic_fallback":
                raise httpx.ReadTimeout("timeout")
            payload = {"candidates": [{"content": {"parts": [{"text": content}]}}]}
        return httpx.Response(200, request=request, json=payload)

    monkeypatch.setattr(httpx.Client, "send", send)
    result, source = extract_intent_with_provider(
        "show cart", api_key="test-groq", model="first", fallback_model="second",
        gemini_api_key="test-google", gemini_model="flash",
    )
    assert source == winner
    assert result.intent == "view_cart"
    count = {"llm:groq": 1, "llm:groq:secondary": 2}.get(winner, 3)
    assert calls == ["first", "second", "google"][:count]


def test_offline_mode_skips_configured_keys():
    _, source = extract_intent_with_provider(
        "show cart", provider="deterministic", api_key="unused", gemini_api_key="unused", gemini_model="flash",
    )
    assert source == "deterministic"
