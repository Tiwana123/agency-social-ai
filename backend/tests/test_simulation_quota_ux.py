"""Simulation Lab quota UX: outcome kinds, retry gate, knowledge price evidence."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ai.usage import AIUsageTracker, parse_groq_rate_limit, usage_tracker
from app.services.automation import _rank_knowledge
from app.db.models import KnowledgeApproval, KnowledgeItem, KnowledgeType
import uuid


def test_parse_groq_rpd_429():
    retry, kind, detail = parse_groq_rate_limit(
        429,
        {"retry-after": "120", "x-ratelimit-remaining-requests": "0", "x-ratelimit-limit-requests": "100"},
        {
            "error": {
                "message": (
                    "Rate limit reached for model `openai/gpt-oss-20b` on requests per day (RPD): "
                    "Limit 100, Used 100, Requested 1."
                )
            }
        },
    )
    assert retry == 120
    assert kind == "rpd"
    assert "100" in detail


def test_usage_tracker_exposes_retry_after():
    tracker = AIUsageTracker()
    tracker.record_rate_limit(30, kind="rpd", detail="daily cap")
    snap = tracker.snapshot()
    assert snap.rate_limited is True
    assert snap.retry_after_seconds >= 1
    assert snap.provider_limit_kind == "rpd"
    ok, reason = tracker.can_request(8)
    assert ok is False
    assert "Retry" in reason or "retry" in reason.lower()


def test_rank_knowledge_finds_hyaluronic_price():
    brand_id = uuid.uuid4()
    items = [
        KnowledgeItem(
            id=uuid.uuid4(),
            brand_id=brand_id,
            title="Hyaluronic Acid Serum",
            content="Name: Hyaluronic Acid Serum\nListed price: Rs. 3,250 (from storefront product JSON)\nURL: https://derien.pk/products/hyaluronic-acid-serum",
            knowledge_type=KnowledgeType.product,
            approval_status=KnowledgeApproval.approved,
        ),
        KnowledgeItem(
            id=uuid.uuid4(),
            brand_id=brand_id,
            title="Safety & medical boundaries",
            content="Do not give medical advice.",
            knowledge_type=KnowledgeType.policy,
            approval_status=KnowledgeApproval.approved,
        ),
    ]
    ranked = _rank_knowledge(items, ["What's the price of your Hyaluronic Acid Serum?"], limit=5)
    assert ranked
    assert "Hyaluronic" in ranked[0].title
    assert "3,250" in ranked[0].content or "3250" in ranked[0].content.replace(",", "")


@pytest.mark.asyncio
async def test_ai_status_and_retry_when_rate_limited(
    auth_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    from app.core.config import get_settings

    # Disable Gemini fallback so this test isolates primary quota blocking
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "none")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    usage_tracker.reset()
    status = await auth_client.get("/api/simulation/ai-status")
    assert status.status_code == 200
    body = status.json()
    assert body["provider"]
    assert body["model"]
    assert body["local_max_requests_per_minute"] <= 10
    assert body["published_free_tier"]["rpd"] == 100
    assert "fallback_provider" in body

    # Force a local provider cooldown and ensure retry refuses to invent
    usage_tracker.record_rate_limit(60, kind="rpd", detail="test daily cap")
    # Need a conversation id — prepare derien + inject without AI
    prep = await auth_client.post(
        "/api/simulation/prepare-derien",
        json={"reseed": False, "approve_pending_knowledge": True},
    )
    assert prep.status_code == 200, prep.text
    brand_id = prep.json()["brand_id"]
    injected = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "Hi! What's the price of your Hyaluronic Acid Serum?",
            "customer_name": "Retry Tester",
            "run_ai": False,
        },
    )
    assert injected.status_code == 200
    conv_id = injected.json()["conversation_id"]
    retry = await auth_client.post(
        "/api/simulation/retry",
        json={"conversation_id": conv_id, "force": True},
    )
    assert retry.status_code == 200
    data = retry.json()
    assert data["outcome_kind"] == "rate_limited"
    assert data["status"] == "rate_limited"
    assert "invent" in (data.get("rate_limit_detail") or data.get("decision_summary") or "").lower() or data.get(
        "retry_after_seconds", 0
    ) >= 1
    usage_tracker.reset()
