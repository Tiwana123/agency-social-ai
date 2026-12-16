"""Inbound webhook duplicate protection by external_id."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, SocialAccount, SocialPlatform
from app.services.derien_seed import ensure_derien_poc
from app.services.webhooks import process_meta_webhook


@pytest.mark.asyncio
async def test_duplicate_inbound_mid_skipped(auth_client: AsyncClient, db_session: AsyncSession):
    admin_id = (await auth_client.get("/api/auth/me")).json()["id"]
    result = await ensure_derien_poc(db_session, UUID(admin_id))
    await db_session.commit()
    brand_id = UUID(str(result["brand_id"]))

    account = (
        await db_session.execute(
            select(SocialAccount).where(
                SocialAccount.brand_id == brand_id,
                SocialAccount.platform == SocialPlatform.instagram,
            )
        )
    ).scalars().first()
    assert account is not None
    page_id = account.page_id or account.external_id
    mid = f"dedupe_mid_{uuid4().hex[:10]}"

    payload = {
        "object": "instagram",
        "entry": [
            {
                "id": page_id,
                "messaging": [
                    {
                        "sender": {"id": "cust_dedupe_1"},
                        "message": {"mid": mid, "text": "Hello from webhook once"},
                    }
                ],
            }
        ],
    }

    first = await process_meta_webhook(db_session, payload)
    await db_session.commit()
    second = await process_meta_webhook(db_session, payload)
    await db_session.commit()

    assert first.get("processed", 0) >= 1
    assert second.get("processed", 0) == 0

    count = await db_session.scalar(
        select(func.count()).select_from(Message).where(
            Message.brand_id == brand_id, Message.external_id == mid
        )
    )
    assert count == 1
