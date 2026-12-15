from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    BrandAutomationSettings,
    Conversation,
    Message,
    MessageChannel,
)
from app.services.meta_send import hide_comment


async def maybe_moderate_comment(
    db: AsyncSession,
    brand_id: uuid.UUID,
    conv: Conversation,
    msg: Message,
) -> None:
    if conv.channel not in (MessageChannel.fb_comment, MessageChannel.ig_comment):
        return
    result = await db.execute(
        select(BrandAutomationSettings).where(BrandAutomationSettings.brand_id == brand_id)
    )
    auto = result.scalar_one_or_none()
    if not auto or not auto.moderate_comments:
        return

    body_l = (msg.body or "").lower()
    spam_keywords = [str(k).lower() for k in (auto.spam_keywords or [])]
    if not spam_keywords:
        spam_keywords = ["buy followers", "crypto giveaway", "nude", "xxx"]

    if any(k in body_l for k in spam_keywords):
        # Hide — never delete
        if msg.external_id:
            await hide_comment(db, brand_id, msg.external_id, conv.platform)
        msg.is_hidden_comment = True
        msg.classification = "spam_hidden"
        await db.flush()
