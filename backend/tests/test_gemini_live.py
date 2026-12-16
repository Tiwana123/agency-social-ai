"""Live Gemini API tests.

Skipped unless GEMINI_API_KEY is set. Does not invent keys or enable paid billing.
Mocked unit tests cover failover wiring; these prove real Gemini replies.
"""

from __future__ import annotations

import os

import pytest

from app.core.config import get_settings
from app.services.ai.adapter import get_ai_adapter
from app.services.ai.usage import reset_all_trackers, usage_tracker

GEMINI_KEY = os.environ.get("GEMINI_API_KEY") or ""

pytestmark = pytest.mark.skipif(
    not GEMINI_KEY.strip(),
    reason="Set GEMINI_API_KEY in .env to run live Gemini tests",
)


@pytest.fixture(autouse=True)
def _force_gemini_env(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setenv("GEMINI_MODEL", os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "none")
    monkeypatch.setenv("AI_MAX_REQUESTS_PER_MINUTE", "30")
    get_settings.cache_clear()
    reset_all_trackers()
    usage_tracker.reset()
    yield
    reset_all_trackers()
    usage_tracker.reset()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_live_gemini_derien_price_reply():
    adapter = get_ai_adapter()
    assert get_settings().ai_provider == "gemini"
    result = await adapter.generate_reply(
        system_prompt=(
            "You are De Rien Care Guide for De Rien Skincare. Tone: calm and helpful. "
            "Use only approved knowledge. Never invent prices. Reply as JSON with keys "
            "reply, classification, confidence, should_escalate, reason."
        ),
        user_messages=["What's the price of your Hyaluronic Acid Serum?"],
        knowledge_snippets=[
            "Hyaluronic Acid Serum: Name: Hyaluronic Acid Serum. "
            "Listed price: Rs. 3,250 (from storefront product JSON). "
            "URL: https://derien.pk/products/hyaluronic-acid-serum",
            "Safety: Do not give medical advice.",
        ],
        customer_memory="",
    )
    assert result.provider == "gemini"
    assert result.classification not in {
        "error",
        "provider_error",
        "timeout",
        "rate_limited",
        "parse_error",
    }, result.reason
    if result.reply:
        assert result.should_escalate is False
        lower = result.reply.lower().replace(",", "")
        assert "3250" in lower or "3,250" in result.reply
    else:
        assert result.should_escalate is True


@pytest.mark.asyncio
async def test_live_gemini_missing_knowledge_escalates():
    adapter = get_ai_adapter()
    result = await adapter.generate_reply(
        system_prompt=(
            "You are De Rien Care Guide. Never invent. Escalate when knowledge is missing."
        ),
        user_messages=["What is the wholesale carton price for 500 units shipped to Mars?"],
        knowledge_snippets=[
            "Shipping: Domestic delivery timelines vary by city in Pakistan.",
        ],
        customer_memory="",
    )
    assert result.provider == "gemini"
    assert result.classification not in {"error", "provider_error", "timeout", "rate_limited"}
    assert result.should_escalate is True
    assert result.reply is None
