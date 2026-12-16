"""Unit tests for Gemini provider wiring + Groq→Gemini failover (mocked HTTP)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import get_settings
from app.services.ai.adapter import (
    FailoverAIAdapter,
    OpenAICompatibleAdapter,
    fallback_available,
    get_ai_adapter,
)
from app.services.ai.usage import reset_all_trackers, tracker_for, usage_tracker


@pytest.fixture(autouse=True)
def _reset_trackers_and_settings():
    reset_all_trackers()
    usage_tracker.reset()
    get_settings.cache_clear()
    yield
    reset_all_trackers()
    usage_tracker.reset()
    get_settings.cache_clear()


def _mock_json_response(payload: dict, *, status: int = 200, headers: dict | None = None):
    response = MagicMock()
    response.status_code = status
    response.headers = headers or {}
    response.json.return_value = payload
    response.text = json.dumps(payload)
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post = AsyncMock(return_value=response)
    return mock_client


@pytest.mark.asyncio
async def test_get_ai_adapter_gemini_primary(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "none")
    get_settings.cache_clear()

    adapter = get_ai_adapter()
    assert isinstance(adapter, OpenAICompatibleAdapter)
    assert adapter.provider == "gemini"
    assert adapter.model == "gemini-3.5-flash-lite"
    assert "generativelanguage.googleapis.com" in adapter.base_url
    assert adapter.api_key == "test-gemini-key"


@pytest.mark.asyncio
async def test_get_ai_adapter_wraps_failover_when_gemini_key_set(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_API_KEY", "test-groq-key")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    get_settings.cache_clear()

    adapter = get_ai_adapter()
    assert isinstance(adapter, FailoverAIAdapter)
    assert adapter.primary.provider == "groq"
    assert adapter.fallback.provider == "gemini"
    assert fallback_available() is True


@pytest.mark.asyncio
async def test_failover_not_wrapped_without_gemini_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_API_KEY", "test-groq-key")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    adapter = get_ai_adapter()
    assert isinstance(adapter, OpenAICompatibleAdapter)
    assert adapter.provider == "groq"
    assert fallback_available() is False


@pytest.mark.asyncio
async def test_failover_uses_gemini_once_on_groq_429(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_API_KEY", "test-groq-key")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("AI_MAX_REQUESTS_PER_MINUTE", "100")
    get_settings.cache_clear()

    groq_429 = MagicMock()
    groq_429.status_code = 429
    groq_429.headers = {"retry-after": "30"}
    groq_429.json.return_value = {
        "error": {"message": "Rate limit reached for model on requests per day (RPD)"}
    }
    groq_429.text = "rate limited"

    gemini_ok = MagicMock()
    gemini_ok.status_code = 200
    gemini_ok.headers = {}
    gemini_payload = {
        "reply": "Our Hyaluronic Acid Serum is Rs. 3,250.",
        "classification": "pricing",
        "confidence": 0.92,
        "should_escalate": False,
        "reason": "Matched approved product knowledge",
    }
    gemini_ok.json.return_value = {
        "model": "gemini-3.5-flash-lite",
        "choices": [{"message": {"content": json.dumps(gemini_payload)}}],
        "usage": {"total_tokens": 80},
    }
    gemini_ok.text = "ok"

    call_count = {"n": 0}

    async def _post(*_args, **_kwargs):
        call_count["n"] += 1
        return groq_429 if call_count["n"] == 1 else gemini_ok

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post = AsyncMock(side_effect=_post)

    adapter = get_ai_adapter()
    with patch("app.services.ai.adapter.httpx.AsyncClient", return_value=mock_client):
        result = await adapter.generate_reply(
            system_prompt="You are De Rien Care Guide. Use only approved knowledge.",
            user_messages=["What's the price of Hyaluronic Acid Serum?"],
            knowledge_snippets=[
                "Hyaluronic Acid Serum: Listed price Rs. 3,250 (approved knowledge)."
            ],
            customer_memory="",
        )

    assert call_count["n"] == 2  # primary once, fallback once — no duplicate storm
    assert result.provider == "gemini"
    assert result.reply and "3,250" in result.reply
    assert result.should_escalate is False
    assert result.raw.get("fallback_used") is True
    assert result.raw.get("primary_provider") == "groq"
    assert result.raw.get("primary_classification") == "rate_limited"
    # Groq cooldown must not block Gemini tracker
    assert usage_tracker.snapshot().rate_limited is True
    assert tracker_for("gemini").snapshot().rate_limited is False


@pytest.mark.asyncio
async def test_failover_does_not_rerun_intentional_escalate():
    primary = OpenAICompatibleAdapter(
        base_url="https://api.groq.com/openai/v1",
        api_key="k",
        model="openai/gpt-oss-20b",
        provider="groq",
        timeout_seconds=10,
        max_requests_per_minute=100,
        tracker=usage_tracker,
    )
    fallback = OpenAICompatibleAdapter(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key="g",
        model="gemini-3.5-flash-lite",
        provider="gemini",
        timeout_seconds=10,
        max_requests_per_minute=100,
        tracker=tracker_for("gemini"),
    )
    adapter = FailoverAIAdapter(primary, fallback)

    complaint = {
        "reply": None,
        "classification": "complaint",
        "confidence": 0.95,
        "should_escalate": True,
        "reason": "Customer complaint",
    }
    mock_client = _mock_json_response(
        {
            "model": "openai/gpt-oss-20b",
            "choices": [{"message": {"content": json.dumps(complaint)}}],
        }
    )
    with patch("app.services.ai.adapter.httpx.AsyncClient", return_value=mock_client):
        result = await adapter.generate_reply(
            system_prompt="Escalate complaints",
            user_messages=["This is a scam, refund now"],
            knowledge_snippets=["Returns: 30 days"],
            customer_memory="",
        )

    assert mock_client.post.await_count == 1
    assert result.provider == "groq"
    assert result.classification == "complaint"
    assert result.should_escalate is True
    assert result.reply is None


@pytest.mark.asyncio
async def test_groq_remains_selectable_without_removing_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_API_KEY", "keep-groq-key")
    monkeypatch.setenv("AI_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "none")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    settings = get_settings()
    assert settings.ai_provider == "groq"
    assert settings.ai_api_key == "keep-groq-key"
    adapter = get_ai_adapter()
    assert isinstance(adapter, OpenAICompatibleAdapter)
    assert adapter.provider == "groq"
