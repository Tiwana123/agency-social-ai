"""Ops API (Grok Bot layer) and system health — token + session auth."""

from __future__ import annotations

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import KnowledgeApproval, KnowledgeItem
from app.services.derien_seed import ensure_derien_poc

OPS_TOKEN = "test-ops-token-system-completion"


@pytest.fixture(autouse=True)
def _ops_token_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPS_API_TOKEN", OPS_TOKEN)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_ops_requires_auth(client: AsyncClient):
    resp = await client.get("/api/ops/overview")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_ops_token_capabilities_and_overview(client: AsyncClient, db_session: AsyncSession):
    headers = {"Authorization": f"Bearer {OPS_TOKEN}"}
    caps = await client.get("/api/ops/capabilities", headers=headers)
    assert caps.status_code == 200, caps.text
    body = caps.json()
    assert body["customer_reply_engine"] == "groq_primary_gemini_fallback"
    assert body["grok_bot_role"] == "agency_ops_assistant_only"
    assert body["integration_status"] == "prepared"
    assert body["meta_live"] is False

    overview = await client.get("/api/ops/overview", headers=headers)
    assert overview.status_code == 200
    assert "brands" in overview.json()

    health = await client.get("/api/system/health", headers=headers)
    assert health.status_code == 200, health.text
    h = health.json()
    assert h["status"] in {"ok", "degraded"}
    assert h["database"]["ok"] is True
    assert h["meta"]["live_messaging"] is False
    assert "ai" in h


@pytest.mark.asyncio
async def test_ops_approve_knowledge_requires_confirm(
    auth_client: AsyncClient, db_session: AsyncSession
):
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    await ensure_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()

    item = (
        await db_session.execute(
            select(KnowledgeItem).where(
                KnowledgeItem.approval_status.in_(
                    [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
                )
            )
        )
    ).scalars().first()
    if item is None:
        pytest.skip("No pending knowledge after De Rien seed")

    headers = {"Authorization": f"Bearer {OPS_TOKEN}"}
    denied = await auth_client.post(
        "/api/ops/approve-knowledge",
        headers=headers,
        json={"knowledge_id": str(item.id), "confirm": False},
    )
    assert denied.status_code == 400

    ok = await auth_client.post(
        "/api/ops/approve-knowledge",
        headers=headers,
        json={"knowledge_id": str(item.id), "confirm": True},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "approved"

    report = await auth_client.get("/api/ops/daily-report", headers=headers)
    assert report.status_code == 200
    assert report.json()["window_hours"] == 24


@pytest.mark.asyncio
async def test_system_health_via_session(auth_client: AsyncClient):
    resp = await auth_client.get("/api/system/health")
    assert resp.status_code == 200
    assert resp.json()["database"]["ok"] is True
