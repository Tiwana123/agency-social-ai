"""De Rien Skincare POC: dynamic knowledge sources, approval gate, isolation, live Groq."""

from __future__ import annotations

import os
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Brand
from app.services.derien_seed import DERIEN_SLUG, ensure_derien_poc, reseed_derien_poc


async def _approve_all_pending(client: AsyncClient, brand_id: str) -> int:
    knowledge = await client.get(f"/api/brands/{brand_id}/knowledge?limit=200")
    assert knowledge.status_code == 200
    approved = 0
    for item in knowledge.json()["items"]:
        if item["approval_status"] != "approved":
            resp = await client.post(f"/api/brands/{brand_id}/knowledge/{item['id']}/approve")
            assert resp.status_code == 200
            approved += 1
    return approved


@pytest.mark.asyncio
async def test_derien_seed_sources_and_pending_extract(
    auth_client: AsyncClient, db_session: AsyncSession
):
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    result = await reseed_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()
    assert result["seeded"] is True
    assert result["slug"] == DERIEN_SLUG
    assert result["confirmation_needed"]
    extract = result.get("knowledge_extract") or {}
    assert extract.get("instagram_status") == "awaiting_meta"
    assert extract.get("pending_approval_count", 0) >= 1

    status = await auth_client.get("/api/settings/derien-poc")
    assert status.status_code == 200
    body = status.json()
    assert body["present"] is True
    assert body["knowledge_count"] >= 2
    assert body["pending_knowledge_count"] >= 1
    assert body["approved_knowledge_count"] >= 1  # safety rails
    kinds = {s["kind"] for s in body["knowledge_sources"]}
    assert "website" in kinds
    assert "instagram" in kinds
    ig = next(s for s in body["knowledge_sources"] if s["kind"] == "instagram")
    assert ig["status"] == "awaiting_meta"

    brands = await auth_client.get("/api/brands")
    derien = next(b for b in brands.json()["items"] if b["slug"] == DERIEN_SLUG)
    assert derien["is_demo"] is False

    sources = await auth_client.get(f"/api/brands/{derien['id']}/knowledge/sources")
    assert sources.status_code == 200
    assert len(sources.json()) >= 2

    knowledge = await auth_client.get(f"/api/brands/{derien['id']}/knowledge?limit=200")
    assert knowledge.status_code == 200
    items = knowledge.json()["items"]
    assert any(k["title"] == "Safety & medical boundaries" for k in items)
    # Extracted website pages must not be auto-approved
    url_backed = [k for k in items if k.get("source_url") and k["title"] != "Safety & medical boundaries"]
    if url_backed:
        assert all(k["approval_status"] != "approved" for k in url_backed)

    # Product extract should mention hyaluronic when storefront is reachable
    titles_and_content = " ".join(f"{k['title']} {k['content']}" for k in items).lower()
    assert "hyaluronic" in titles_and_content or extract.get("extract", {}).get("created", 0) >= 1

    inbox = await auth_client.get(f"/api/inbox?brand_id={derien['id']}")
    assert inbox.status_code == 200
    assert inbox.json()["total"] >= 5


@pytest.mark.asyncio
async def test_derien_instagram_sync_does_not_fake_extract(
    auth_client: AsyncClient, db_session: AsyncSession
):
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    await reseed_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()

    derien = next(
        b for b in (await auth_client.get("/api/brands")).json()["items"] if b["slug"] == DERIEN_SLUG
    )
    sources = (await auth_client.get(f"/api/brands/{derien['id']}/knowledge/sources")).json()
    ig = next(s for s in sources if s["kind"] == "instagram")
    sync = await auth_client.post(f"/api/brands/{derien['id']}/knowledge/sources/{ig['id']}/sync")
    assert sync.status_code == 200
    body = sync.json()
    assert body["status"] == "awaiting_meta"
    assert "Meta" in body["message"]


@pytest.mark.asyncio
async def test_derien_approve_refresh_and_ai_retrieval(
    auth_client: AsyncClient, db_session: AsyncSession
):
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    await reseed_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()

    derien = next(
        b for b in (await auth_client.get("/api/brands")).json()["items"] if b["slug"] == DERIEN_SLUG
    )
    brand_id = derien["id"]

    approved_n = await _approve_all_pending(auth_client, brand_id)
    assert approved_n >= 1

    approved = await auth_client.get(
        f"/api/brands/{brand_id}/knowledge?approval_status=approved&limit=200"
    )
    assert approved.json()["total"] >= 2

    # Manual daily refresh should keep unchanged items approved; simulate change via item refresh
    refresh = await auth_client.post(f"/api/brands/{brand_id}/knowledge/refresh-daily")
    assert refresh.status_code == 200
    assert refresh.json()["status"] == "ok"

    # Website source sync is allowed
    sources = (await auth_client.get(f"/api/brands/{brand_id}/knowledge/sources")).json()
    website = next(s for s in sources if s["kind"] == "website")
    sync = await auth_client.post(f"/api/brands/{brand_id}/knowledge/sources/{website['id']}/sync")
    assert sync.status_code == 200
    assert sync.json()["status"] in {"ok", "skipped", "error"}

    # AI path: process a product enquiry (demo or groq depending on env)
    inbox = await auth_client.get(f"/api/inbox?brand_id={brand_id}&unanswered=true")
    items = inbox.json()["items"]
    assert items
    conv = next(
        (c for c in items if "Sara" in (c.get("customer_name") or "")),
        items[0],
    )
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
    assert body["status"] in {"replied", "escalated"}


@pytest.mark.asyncio
async def test_refresh_marks_changed_knowledge_for_approval(
    auth_client: AsyncClient, db_session: AsyncSession
):
    """If approved URL content changes on refresh, it must leave the approved set."""
    brand = (
        await auth_client.post("/api/brands", json={"name": "Refresh Gate Brand"})
    ).json()
    brand_id = brand["id"]

    imported = await auth_client.post(
        f"/api/brands/{brand_id}/knowledge/from-url",
        data={"url": "https://derien.pk/policies/shipping-policy", "refresh_daily": "true"},
    )
    assert imported.status_code == 201, imported.text
    imported_id = imported.json()["id"]
    assert imported.json()["approval_status"] == "unapproved"

    await auth_client.post(f"/api/brands/{brand_id}/knowledge/{imported_id}/approve")
    # Second refresh of same URL should be unchanged (still approved) unless site changed
    refreshed = await auth_client.post(f"/api/brands/{brand_id}/knowledge/{imported_id}/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] in {"unchanged", "changed_needs_approval"}
    item = await auth_client.get(f"/api/brands/{brand_id}/knowledge/{imported_id}")
    if refreshed.json()["status"] == "unchanged":
        assert item.json()["approval_status"] == "approved"
    else:
        assert item.json()["approval_status"] in {"proposed", "unapproved"}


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
        "Hyaluronic" not in k["title"] and "Hyaluronic" not in k["content"]
        for k in cross.json()["items"]
    )


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (os.environ.get("AI_API_KEY") or os.environ.get("GROQ_API_KEY")),
    reason="Live Groq key required",
)
async def test_derien_live_groq_scenarios(auth_client: AsyncClient, db_session: AsyncSession):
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
    await _approve_all_pending(auth_client, derien["id"])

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
        assert body.get("provider") in {"groq", "gemini"}, body
        assert body.get("delivery_status") == "poc_local" or "Meta" in str(
            body.get("delivery_label") or ""
        )

    assert outcomes
    assert all(o.get("provider") in {"groq", "gemini"} for o in outcomes)
    # At least one grounded reply OR a deliberate escalate class (including order lookup)
    assert any(o["status"] == "replied" for o in outcomes) or any(
        o.get("classification")
        in {
            "uncertain",
            "complaint",
            "sensitive_health",
            "pricing",
            "faq",
            "product",
            "order_status",
            "spam_abuse",
        }
        for o in outcomes
    )
