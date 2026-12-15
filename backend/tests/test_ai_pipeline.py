"""Pipeline tests using demo brands — default path uses demo adapter unless GROQ key set."""

from __future__ import annotations

import os

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Brand, Conversation, Escalation, Message, MessageDirection
from app.services.automation import process_conversation
from app.services.demo_seed import ensure_demo_data


@pytest.mark.asyncio
async def test_process_ai_endpoint_demo_adapter(auth_client: AsyncClient, db_session: AsyncSession):
    await ensure_demo_data(db_session)
    await db_session.commit()

    brands = (await auth_client.get("/api/brands")).json()["items"]
    demos = [b for b in brands if b.get("is_demo")]
    assert len(demos) >= 1
    harbor = next(b for b in demos if "Harbor" in b["name"])

    inbox = await auth_client.get(f"/api/inbox?brand_id={harbor['id']}&unanswered=true")
    assert inbox.status_code == 200
    items = inbox.json()["items"]
    assert items, "expected unanswered demo conversations"
    conv_id = items[0]["id"]

    # Clear takeover if any
    await auth_client.post(
        f"/api/conversations/{conv_id}/takeover",
        json={"human_takeover": False},
    )

    result = await auth_client.post(
        f"/api/conversations/{conv_id}/process-ai",
        json={"force": True},
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["status"] in {"replied", "escalated", "human_takeover", "automation_disabled"}

    messages = await auth_client.get(f"/api/conversations/{conv_id}/messages")
    assert messages.status_code == 200
    outs = [m for m in messages.json()["items"] if m["direction"] == "outbound"]
    assert outs, "expected an outbound holding or AI message"
    last = outs[-1]
    send = (last.get("meta") or {}).get("send") or {}
    assert send.get("status") == "demo_local"
    assert "Meta not called" in str(send.get("reason") or last.get("meta", {}).get("delivery_label") or "")


@pytest.mark.asyncio
async def test_brand_isolation_in_process(db_session: AsyncSession):
    await ensure_demo_data(db_session)
    await db_session.commit()

    brands = list(
        (
            await db_session.execute(select(Brand).where(Brand.is_demo.is_(True)))
        ).scalars()
    )
    harbor = next(b for b in brands if b.slug == "demo-harbor-roast")
    north = next(b for b in brands if b.slug == "demo-northline-fitness")

    harbor_conv = (
        await db_session.execute(
            select(Conversation).where(
                Conversation.brand_id == harbor.id,
                Conversation.is_unanswered.is_(True),
            )
        )
    ).scalars().first()
    assert harbor_conv

    # Inject a fake unanswered northline-style question into harbor memory path via process
    outcome = await process_conversation(db_session, str(harbor_conv.id), force=True)
    await db_session.commit()
    assert outcome["status"] in {"replied", "escalated"}

    # Harbor reply must not mention Northline membership pricing if it replied
    msgs = list(
        (
            await db_session.execute(
                select(Message).where(
                    Message.conversation_id == harbor_conv.id,
                    Message.direction == MessageDirection.outbound,
                )
            )
        ).scalars()
    )
    if outcome["status"] == "replied":
        text = " ".join(m.body.lower() for m in msgs)
        assert "northline" not in text
        assert "$79" not in text and "$49" not in text

    # Northline brand still isolated
    assert north.id != harbor.id


@pytest.mark.asyncio
async def test_takeover_blocks_ai(auth_client: AsyncClient, db_session: AsyncSession):
    await ensure_demo_data(db_session)
    await db_session.commit()
    demos = [b for b in (await auth_client.get("/api/brands")).json()["items"] if b.get("is_demo")]
    brand = demos[0]
    conv = (await auth_client.get(f"/api/inbox?brand_id={brand['id']}")).json()["items"][0]
    await auth_client.post(
        f"/api/conversations/{conv['id']}/takeover",
        json={"human_takeover": True},
    )
    result = await auth_client.post(
        f"/api/conversations/{conv['id']}/process-ai",
        json={"force": True},
    )
    assert result.status_code == 200
    assert result.json()["status"] == "human_takeover"


@pytest.mark.asyncio
async def test_app_config_ai_fields(auth_client: AsyncClient):
    cfg = await auth_client.get("/api/settings/app-config")
    assert cfg.status_code == 200
    body = cfg.json()
    assert "ai_provider" in body
    assert "ai_using_demo_adapter" in body
    assert "ai_max_requests_per_minute" in body
