"""Unit tests for AI adapters — mocked HTTP does NOT prove live Groq."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.services.ai.adapter import OpenAICompatibleAdapter
from app.services.ai.demo_adapter import DemoAIAdapter
from app.services.ai.usage import AIUsageTracker, usage_tracker


@pytest.fixture(autouse=True)
def _reset_usage():
    usage_tracker.reset()
    yield
    usage_tracker.reset()


@pytest.mark.asyncio
async def test_demo_knowledge_match():
    adapter = DemoAIAdapter()
    result = await adapter.generate_reply(
        system_prompt="Harbor Barista",
        user_messages=["Do you offer free shipping?"],
        knowledge_snippets=[
            "Shipping policy: Free shipping over $45 in the US.",
            "Hours: Open 9-5.",
        ],
        customer_memory="",
    )
    assert result.should_escalate is False
    assert result.reply
    assert result.provider == "demo"
    assert "shipping" in result.reply.lower() or "45" in result.reply


@pytest.mark.asyncio
async def test_demo_missing_knowledge_escalates():
    adapter = DemoAIAdapter()
    result = await adapter.generate_reply(
        system_prompt="x",
        user_messages=["What is the secret launch date of product Z?"],
        knowledge_snippets=["Hours: Open 9-5 weekdays."],
        customer_memory="",
    )
    assert result.should_escalate is True
    assert result.reply is None


@pytest.mark.asyncio
async def test_demo_complaint_and_health():
    adapter = DemoAIAdapter()
    complaint = await adapter.generate_reply(
        system_prompt="x",
        user_messages=["This is terrible, I hate you, refund now"],
        knowledge_snippets=["Returns: 30 days."],
        customer_memory="",
    )
    assert complaint.classification == "complaint"
    assert complaint.should_escalate

    health = await adapter.generate_reply(
        system_prompt="x",
        user_messages=["Can this cure my cancer?"],
        knowledge_snippets=["Glow Serum: fragrance-free."],
        customer_memory="",
    )
    assert health.classification == "sensitive_health"
    assert health.should_escalate


@pytest.mark.asyncio
async def test_demo_moderation_spam():
    adapter = DemoAIAdapter()
    hit = await adapter.moderate_comment(
        comment_body="Buy followers cheap!!! crypto giveaway",
        spam_keywords=["buy followers", "crypto giveaway"],
    )
    assert hit.action == "hide"
    allow = await adapter.moderate_comment(
        comment_body="Love the new blend!",
        spam_keywords=["buy followers"],
    )
    assert allow.action == "allow"


@pytest.mark.asyncio
async def test_openai_compatible_missing_key_escalates():
    adapter = OpenAICompatibleAdapter(
        base_url="https://api.groq.com/openai/v1",
        api_key="",
        model="llama-3.1-8b-instant",
        provider="groq",
        timeout_seconds=10,
        max_requests_per_minute=25,
    )
    result = await adapter.generate_reply(
        system_prompt="x",
        user_messages=["hi"],
        knowledge_snippets=["FAQ: hello"],
        customer_memory="",
    )
    assert result.should_escalate
    assert "AI_API_KEY" in result.reason


@pytest.mark.asyncio
async def test_openai_compatible_rate_limit_429():
    adapter = OpenAICompatibleAdapter(
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model="llama-3.1-8b-instant",
        provider="groq",
        timeout_seconds=10,
        max_requests_per_minute=100,
    )

    response = MagicMock()
    response.status_code = 429
    response.headers = {"retry-after": "30"}
    response.json.return_value = {"error": {"message": "rate limited"}}
    response.text = '{"error":"rate limited"}'

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post = AsyncMock(return_value=response)

    with patch("app.services.ai.adapter.httpx.AsyncClient", return_value=mock_client):
        result = await adapter.generate_reply(
            system_prompt="x",
            user_messages=["How much is membership?"],
            knowledge_snippets=["Plus membership is $79/mo."],
            customer_memory="",
        )
    assert result.should_escalate
    assert result.classification == "rate_limited"
    assert result.reply is None


@pytest.mark.asyncio
async def test_openai_compatible_success_json():
    adapter = OpenAICompatibleAdapter(
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model="llama-3.1-8b-instant",
        provider="groq",
        timeout_seconds=10,
        max_requests_per_minute=100,
    )
    payload = {
        "reply": "Plus is $79/mo with classes included.",
        "classification": "pricing",
        "confidence": 0.91,
        "should_escalate": False,
        "reason": "Matched membership knowledge",
    }
    response = MagicMock()
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {
        "model": "llama-3.1-8b-instant",
        "choices": [{"message": {"content": json.dumps(payload)}}],
        "usage": {"total_tokens": 120},
    }

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post = AsyncMock(return_value=response)

    with patch("app.services.ai.adapter.httpx.AsyncClient", return_value=mock_client):
        result = await adapter.generate_reply(
            system_prompt="Northline Coach",
            user_messages=["How much is the Plus membership?"],
            knowledge_snippets=["Membership tiers: Plus $79/mo (classes included)."],
            customer_memory="",
        )
    assert result.should_escalate is False
    assert result.reply and "79" in result.reply
    assert result.provider == "groq"
    assert result.classification == "pricing"


@pytest.mark.asyncio
async def test_openai_compatible_timeout_escalates():
    adapter = OpenAICompatibleAdapter(
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model="llama-3.1-8b-instant",
        provider="groq",
        timeout_seconds=1,
        max_requests_per_minute=100,
    )
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post = AsyncMock(side_effect=httpx.TimeoutException("timeout"))

    with patch("app.services.ai.adapter.httpx.AsyncClient", return_value=mock_client):
        result = await adapter.generate_reply(
            system_prompt="x",
            user_messages=["hi"],
            knowledge_snippets=["FAQ: hi"],
            customer_memory="",
        )
    assert result.should_escalate
    assert result.classification == "timeout"


def test_usage_tracker_local_cap():
    tracker = AIUsageTracker()
    for _ in range(3):
        tracker.record_success()
    ok, _ = tracker.can_request(3)
    assert ok is False
    snap = tracker.snapshot()
    assert snap.requests_last_minute == 3
