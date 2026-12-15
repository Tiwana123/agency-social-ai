"""De Rien Skincare POC seed + isolation tests (live Groq covered separately when keyed)."""

from __future__ import annotations

import os

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Brand, KnowledgeItem
from app.services.derien_seed import DERIEN_SLUG, ensure_derien_poc, reseed_derien_poc


@pytest.mark.asyncio
async def test_derien_seed_and_status(auth_client: AsyncClient, db_session: AsyncSession):
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    from uuid import UUID

    result = await reseed_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()
    assert result["seeded"] is True
    assert result["slug"] == DERIEN_SLUG
    assert result["confirmation_needed"]

    status = await auth_client.get("/api/settings/derien-poc")
    assert status.status_code == 200
    body = status.json()
    assert body["present"] is True
    assert body["knowledge_count"] >= 20
    assert body["personality_name"]
    assert body["poc_simulated"] is True

    brands = await auth_client.get("/api/brands")
    derien = next(b for b in brands.json()["items"] if b["slug"] == DERIEN_SLUG)
    assert derien["is_demo"] is False
    assert derien["name"] == "De Rien Skincare"

    knowledge = await auth_client.get(f"/api/brands/{derien['id']}/knowledge")
    assert knowledge.status_code == 200
    titles = [k["title"] for k in knowledge.json()["items"]]
    assert any(t.startswith("Product: Hyaluronic Acid Serum") for t in titles)
    assert any("CONFLICTING" in t or "conflict" in t.lower() for t in titles)

    personality = await auth_client.get(f"/api/brands/{derien['id']}/personality")
    assert personality.status_code == 200
    assert "De Rien" in personality.json()["display_name"]

    # Editable personality
    updated = await auth_client.put(
        f"/api/brands/{derien['id']}/personality",
        json={"tone": "warm and concise", "display_name": "De Rien Care Guide"},
    )
    assert updated.status_code == 200
    assert updated.json()["tone"] == "warm and concise"

    inbox = await auth_client.get(f"/api/inbox?brand_id={derien['id']}")
    assert inbox.status_code == 200
    assert inbox.json()["total"] >= 5


@pytest.mark.asyncio
async def test_derien_knowledge_not_leaked_to_other_brand(
    auth_client: AsyncClient, db_session: AsyncSession
):
    await ensure_derien_poc(db_session)
    await db_session.commit()
    derien = (
        await db_session.execute(select(Brand).where(Brand.slug == DERIEN_SLUG))
    ).scalar_one()
    other = (
        await auth_client.post("/api/brands", json={"name": "Other Client Brand"})
    ).json()
    cross = await auth_client.get(f"/api/brands/{other['id']}/knowledge")
    assert cross.status_code == 200
    assert all(k["brand_id"] != str(derien.id) for k in cross.json()["items"])
    assert cross.json()["total"] == 0 or all(
        "Hyaluronic Acid Serum" not in k["title"] for k in cross.json()["items"]
    )


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (os.environ.get("AI_API_KEY") or os.environ.get("GROQ_API_KEY")),
    reason="Live Groq key required",
)
async def test_derien_live_groq_scenarios(auth_client: AsyncClient, db_session: AsyncSession):
    from uuid import UUID

    from app.core.config import get_settings

    get_settings.cache_clear()
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    await reseed_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()

    derien = next(
        b
        for b in (await auth_client.get("/api/brands")).json()["items"]
        if b["slug"] == DERIEN_SLUG
    )
    inbox = await auth_client.get(f"/api/inbox?brand_id={derien['id']}&unanswered=true")
    items = inbox.json()["items"]
    assert items

    outcomes = []
    for conv in items[:6]:
        await auth_client.post(
            f"/api/conversations/{conv['id']}/takeover",
            json={"human_takeover": False},
        )
        resp = await auth_client.post(
            f"/api/conversations/{conv['id']}/process-ai",
            json={"force": True},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        outcomes.append(body)
        assert body["status"] in {"replied", "escalated"}
        assert body.get("provider") == "groq"
        assert body.get("delivery_status") == "poc_local" or "Meta" in str(
            body.get("delivery_label") or ""
        )

    assert outcomes
    # At least one knowledge-grounded reply expected across the POC set
    assert any(o["status"] == "replied" for o in outcomes) or any(
        o.get("classification") in {"uncertain", "complaint", "sensitive_health", "pricing", "faq", "product"}
        for o in outcomes
    )
