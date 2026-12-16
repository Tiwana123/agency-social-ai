"""Broader E2E coverage for system-completion gaps (simulation + reports + takeover)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def _prepare_derien(client: AsyncClient) -> str:
    resp = await client.post(
        "/api/simulation/prepare-derien",
        json={"reseed": True, "approve_pending_knowledge": True},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["brand_id"]


@pytest.mark.asyncio
async def test_unknown_complaint_takeover_pause_and_reports(
    auth_client: AsyncClient, db_session: AsyncSession
):
    brand_id = await _prepare_derien(auth_client)

    unknown = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "Do you ship to Antarctica with next-day customs clearance?",
            "customer_name": "Unknown Asker",
            "run_ai": True,
        },
    )
    assert unknown.status_code == 200, unknown.text
    u = unknown.json()
    assert u["meta_called"] is False
    assert u["ai"]["status"] in {"replied", "escalated"}

    complaint = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "This is unacceptable — I want a refund and a manager now!",
            "customer_name": "Angry Customer",
            "run_ai": True,
        },
    )
    assert complaint.status_code == 200, complaint.text
    c = complaint.json()
    assert c["ai"]["status"] in {"escalated", "replied"}
    conv_id = c["conversation_id"]

    takeover = await auth_client.post(
        f"/api/conversations/{conv_id}/takeover",
        json={"human_takeover": True},
    )
    assert takeover.status_code == 200, takeover.text
    assert takeover.json()["human_takeover"] is True
    assert takeover.json()["automation_paused"] is True

    paused = await auth_client.post(f"/api/brands/{brand_id}/pause")
    assert paused.status_code == 200, paused.text

    resumed = await auth_client.post(f"/api/brands/{brand_id}/resume")
    assert resumed.status_code == 200, resumed.text

    resume_takeover = await auth_client.post(
        f"/api/conversations/{conv_id}/takeover",
        json={"human_takeover": False},
    )
    assert resume_takeover.status_code == 200, resume_takeover.text
    assert resume_takeover.json()["human_takeover"] is False

    reports = await auth_client.get(f"/api/brands/{brand_id}/reports")
    assert reports.status_code == 200, reports.text
    r = reports.json()
    assert "last_24h" in r
    assert "pending_knowledge" in r
    assert r["conversations"] >= 1

    activity = await auth_client.get(f"/api/activity?brand_id={brand_id}&limit=20")
    assert activity.status_code == 200
    body = activity.json()
    assert "items" in body or "total" in body


@pytest.mark.asyncio
async def test_memory_followup_same_customer(auth_client: AsyncClient):
    brand_id = await _prepare_derien(auth_client)
    first = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "My name is Ayesha and I have dry skin.",
            "customer_name": "Ayesha Memory",
            "customer_username": "ayesha.mem",
            "customer_key": "mem_ayesha_1",
            "run_ai": True,
        },
    )
    assert first.status_code == 200, first.text
    conv_id = first.json()["conversation_id"]

    second = await auth_client.post(
        "/api/simulation/inject",
        json={
            "brand_id": brand_id,
            "channel": "ig_dm",
            "body": "What moisturizer do you recommend for me?",
            "customer_name": "Ayesha Memory",
            "customer_username": "ayesha.mem",
            "customer_key": "mem_ayesha_1",
            "conversation_id": conv_id,
            "run_ai": True,
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["conversation_id"] == conv_id
    assert second.json()["ai"]["status"] in {"replied", "escalated"}
