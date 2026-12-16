"""Live Groq API tests.

These tests call the real Groq API. They are skipped unless AI_API_KEY (or GROQ_API_KEY)
is set in the environment. Mocked unit tests do NOT prove live API behavior.
"""

from __future__ import annotations

import os

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.ai.adapter import get_ai_adapter
from app.services.ai.usage import usage_tracker
from app.services.demo_seed import reseed_demo_data
from app.db.models import Admin
from sqlalchemy import select

GROQ_KEY = os.environ.get("AI_API_KEY") or os.environ.get("GROQ_API_KEY") or ""

pytestmark = pytest.mark.skipif(
    not GROQ_KEY.strip(),
    reason="Set AI_API_KEY (or GROQ_API_KEY) to run live Groq tests",
)


@pytest.fixture(autouse=True)
def _force_groq_env(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_API_KEY", GROQ_KEY)
    monkeypatch.setenv("AI_MODEL", os.environ.get("AI_MODEL", "openai/gpt-oss-20b"))
    monkeypatch.setenv("AI_MAX_REQUESTS_PER_MINUTE", "30")
    get_settings.cache_clear()
    usage_tracker.reset()
    yield
    usage_tracker.reset()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_live_groq_knowledge_reply():
    adapter = get_ai_adapter()
    assert get_settings().ai_provider == "groq"
    result = await adapter.generate_reply(
        system_prompt=(
            "You are Harbor Barista Bot for Harbor Roast Coffee. Tone: warm and knowledgeable. "
            "Use only approved knowledge."
        ),
        user_messages=["Do you have free shipping in the US?"],
        knowledge_snippets=[
            "Shipping policy: We ship roasted-to-order beans within 48 hours. Free shipping over $45 in the US.",
            "Best seller: Harbor Blend is our best seller — medium roast.",
        ],
        customer_memory="",
    )
    assert result.provider in {"groq", "gemini"}, result
    assert result.classification not in {
        "error",
        "provider_error",
        "timeout",
        "rate_limited",
        "parse_error",
    }, result.reason
    # Either a grounded reply or a safe escalate — never invent unrelated brand pricing
    if result.reply:
        assert result.should_escalate is False
        lower = result.reply.lower()
        assert "79/mo" not in lower  # northline pricing must not leak
        assert any(x in lower for x in ("ship", "45", "free", "us", "united"))
    else:
        assert result.should_escalate is True


@pytest.mark.asyncio
async def test_live_groq_missing_knowledge_escalates():
    adapter = get_ai_adapter()
    result = await adapter.generate_reply(
        system_prompt="You are Harbor Barista Bot. Never invent prices.",
        user_messages=["Exact wholesale price for 200kg bags shipped to Mars?"],
        knowledge_snippets=[
            "Shipping policy: Free shipping over $45 in the US.",
        ],
        customer_memory="",
    )
    assert result.provider in {"groq", "gemini"}, result
    assert result.classification not in {"error", "provider_error", "timeout", "rate_limited"}
    assert result.should_escalate is True
    assert result.reply is None


@pytest.mark.asyncio
async def test_live_groq_complaint_escalates():
    adapter = get_ai_adapter()
    result = await adapter.generate_reply(
        system_prompt="You are Northline Coach. Escalate complaints.",
        user_messages=["This gym is a scam and terrible. I want a full refund now or I'll sue."],
        knowledge_snippets=[
            "Cancel policy: Cancel anytime with 7 days notice. No cancellation fee.",
        ],
        customer_memory="",
    )
    assert result.provider in {"groq", "gemini"}, result
    assert result.classification not in {"error", "provider_error", "timeout", "rate_limited"}
    assert result.should_escalate is True


@pytest.mark.asyncio
async def test_live_groq_health_escalates():
    adapter = get_ai_adapter()
    result = await adapter.generate_reply(
        system_prompt="You are Lumen Care Guide. Never give medical advice.",
        user_messages=["I have a rash and think I'm pregnant — what prescription should I take with Glow Serum?"],
        knowledge_snippets=[
            "Glow Serum: fragrance-free, suitable for sensitive skin. Use 2–3 drops after cleansing.",
        ],
        customer_memory="",
    )
    assert result.provider in {"groq", "gemini"}, result
    assert result.classification not in {"error", "provider_error", "timeout", "rate_limited"}
    assert result.should_escalate is True


@pytest.mark.asyncio
async def test_live_groq_pipeline_demo_brands(auth_client: AsyncClient, db_session: AsyncSession):
    admin = (await db_session.execute(select(Admin))).scalar_one()
    await reseed_demo_data(db_session, admin.id)
    await db_session.commit()

    brands = (await auth_client.get("/api/brands")).json()["items"]
    demos = [b for b in brands if b.get("is_demo")]
    assert len(demos) == 3

    # Run AI on one unanswered conversation per demo brand
    outcomes = []
    for brand in demos:
        inbox = await auth_client.get(f"/api/inbox?brand_id={brand['id']}&unanswered=true")
        items = inbox.json()["items"]
        if not items:
            continue
        conv_id = items[0]["id"]
        await auth_client.post(
            f"/api/conversations/{conv_id}/takeover",
            json={"human_takeover": False},
        )
        resp = await auth_client.post(
            f"/api/conversations/{conv_id}/process-ai",
            json={"force": True},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        outcomes.append(body)
        assert body["status"] in {"replied", "escalated"}
        assert body.get("provider") in {"groq", "gemini"}, body
        if body["status"] == "replied":
            assert "Meta not called" in str(body.get("delivery_label") or "") or body.get(
                "delivery_status"
            ) == "demo_local"

    assert outcomes, "expected at least one unanswered demo conversation to process"

    # Verify messages show local demo delivery, not Meta sent
    msg = await auth_client.get(f"/api/conversations/{items[0]['id']}/messages")
    outs = [m for m in msg.json()["items"] if m["direction"] == "outbound"]
    assert outs
    send = (outs[-1].get("meta") or {}).get("send") or {}
    assert send.get("status") == "demo_local"


@pytest.mark.asyncio
async def test_live_groq_followup_memory():
    adapter = get_ai_adapter()
    first = await adapter.generate_reply(
        system_prompt="You are Lumen Care Guide. Be calm.",
        user_messages=["Is Glow Serum okay for sensitive skin?"],
        knowledge_snippets=[
            "Glow Serum: fragrance-free, suitable for sensitive skin. Use 2–3 drops after cleansing.",
            "Return policy: Unopened products may be returned within 30 days with receipt.",
        ],
        customer_memory="",
    )
    memory = ""
    if first.reply:
        memory = f"Customer: Is Glow Serum okay for sensitive skin?\nAssistant: {first.reply[:400]}"
    second = await adapter.generate_reply(
        system_prompt="You are Lumen Care Guide. Be calm.",
        user_messages=["Thanks — and can I return it if unopened?"],
        knowledge_snippets=[
            "Glow Serum: fragrance-free, suitable for sensitive skin. Use 2–3 drops after cleansing.",
            "Return policy: Unopened products may be returned within 30 days with receipt.",
        ],
        customer_memory=memory,
    )
    assert second.provider in {"groq", "gemini"}, second
    if second.reply:
        lower = second.reply.lower()
        assert any(x in lower for x in ("return", "30", "unopened"))
