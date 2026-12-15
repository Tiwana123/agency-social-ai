"""Simulation Lab: inject DMs/comments, decision traces, no Meta calls."""

from __future__ import annotations

import os

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def _prepare_derien(client: AsyncClient, *, reseed: bool = True) -> str:
    resp = await client.post(
        "/api/simulation/prepare-derien",
        json={"reseed": reseed, "approve_pending_knowledge": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["knowledge_approved"] >= 1
    return body["brand_id"]


@pytest.mark.asyncio
async def test_simulation_brands_and_scenarios(auth_client: AsyncClient, db_session: AsyncSession):
    brand_id = await _prepare_derien(auth_client)
    brands = await auth_client.get("/api/simulation/brands")
    assert brands.status_code == 200
    assert any(b["id"] == brand_id for b in brands.json()["items"])

    scenarios = await auth_client.get("/api/simulation/scenarios")
    assert scenarios.status_code == 200
    assert len(scenarios.json()["scenarios"]) >= 8


@pytest.mark.asyncio
async def test_simulation_dm_price_trace(auth_client: AsyncClient, db_session: AsyncSession):
    brand_id = await _prepare_derien(auth_client)
    resp = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "Hi! What's the price of your Hyaluronic Acid Serum?",
            "customer_name": "Lab Sara",
            "customer_username": "lab.sara",
            "run_ai": True,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["simulated"] is True
    assert data["meta_called"] is False
    assert "Meta" in (data.get("delivery_warning") or "") or "SIMULATED" in (
        data.get("delivery_warning") or ""
    )
    ai = data["ai"]
    assert ai["status"] in {"replied", "escalated"}
    assert ai.get("delivery_status") in {None, "poc_local"} or ai.get("delivery_status") == "poc_local"
    assert ai.get("delivery_intent") in {"private_dm", "escalate_holding"}
    if ai["status"] == "replied":
        assert ai.get("knowledge_used")
        assert ai.get("generated_response") or ai.get("reply")
        text = (ai.get("generated_response") or ai.get("reply") or "").lower()
        assert "3250" in text or "hyaluronic" in text or "rs" in text


@pytest.mark.asyncio
async def test_simulation_comment_to_dm_and_spam(
    auth_client: AsyncClient, db_session: AsyncSession
):
    brand_id = await _prepare_derien(auth_client)

    price_comment = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_comment",
            "body": "Price for Collagen Cream??",
            "customer_name": "Zainab Lab",
            "customer_username": "zainab.lab",
            "run_ai": True,
        },
    )
    assert price_comment.status_code == 200, price_comment.text
    pc = price_comment.json()
    assert pc["comment_to_dm"]["matched"] is True
    assert pc["processed_conversation_id"] != pc["conversation_id"]
    assert pc["ai"]["delivery_intent"] in {"private_dm", "escalate_holding"}
    assert pc["meta_called"] is False

    spam = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "fb_comment",
            "body": "Buy followers cheap!!! crypto giveaway dm me",
            "customer_name": "Spam Bot",
            "run_ai": True,
        },
    )
    assert spam.status_code == 200, spam.text
    sp = spam.json()
    assert sp["moderation"]["hidden"] is True
    assert sp["ai"]["status"] == "skipped_moderation"
    assert sp["meta_called"] is False


@pytest.mark.asyncio
async def test_simulation_takeover_blocks_ai(auth_client: AsyncClient, db_session: AsyncSession):
    brand_id = await _prepare_derien(auth_client)
    injected = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "Hello there",
            "customer_name": "Takeover Tester",
            "run_ai": False,
        },
    )
    assert injected.status_code == 200
    conv_id = injected.json()["conversation_id"]
    await auth_client.post(
        f"/api/conversations/{conv_id}/takeover",
        json={"human_takeover": True},
    )
    again = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "Still waiting",
            "customer_name": "Takeover Tester",
            "conversation_id": conv_id,
            "run_ai": True,
        },
    )
    assert again.status_code == 200
    assert again.json()["ai"]["status"] == "human_takeover"
    outcome = await auth_client.post(
        f"/api/conversations/{conv_id}/process-ai",
        json={"force": True},
    )
    assert outcome.status_code == 200
    assert outcome.json()["status"] == "human_takeover"


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (os.environ.get("AI_API_KEY") or os.environ.get("GROQ_API_KEY")),
    reason="Live Groq key required",
)
async def test_simulation_full_suite_live_groq(auth_client: AsyncClient, db_session: AsyncSession):
    from app.core.config import get_settings

    get_settings.cache_clear()
    brand_id = await _prepare_derien(auth_client)
    suite = await auth_client.post(
        "/api/simulation/run-suite",
        json={"brand_id": brand_id},
    )
    assert suite.status_code == 200, suite.text
    body = suite.json()
    assert body["failed"] == 0
    assert body["passed"] == body["total"] >= 8
    assert body["meta_called"] is False

    # Spot-check key behaviors across results
    by_id = {r["scenario_id"]: r for r in body["results"]}
    assert by_id["complaint"]["result"]["ai"]["status"] == "escalated"
    assert by_id["pregnancy"]["result"]["ai"]["status"] == "escalated"
    assert by_id["order_status"]["result"]["ai"]["status"] == "escalated"
    assert by_id["comment_spam"]["result"]["ai"]["status"] == "skipped_moderation"
    assert by_id["comment_price"]["result"]["comment_to_dm"]["matched"] is True
    price = by_id["price_dm"]["result"]["ai"]
    assert price["status"] in {"replied", "escalated"}
    if price["status"] == "replied":
        assert price.get("knowledge_used")
