from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ActivityCategory,
    Brand,
    BrandAutomationSettings,
    Conversation,
    Message,
    MessageChannel,
)
from app.services.activity import log_activity
from app.services.ai import get_ai_adapter
from app.services.meta_send import hide_comment

logger = logging.getLogger(__name__)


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

    # Fast keyword path first (works offline / without burning free-tier quota)
    keyword_hit = any(k in body_l for k in spam_keywords)
    action = "hide" if keyword_hit else None
    classification = "spam_hidden" if keyword_hit else None
    reason = "Matched spam keyword" if keyword_hit else None
    provider = "keyword"

    if not keyword_hit:
        try:
            adapter = get_ai_adapter()
            ai_result = await adapter.moderate_comment(
                comment_body=msg.body or "",
                spam_keywords=spam_keywords,
            )
            action = ai_result.action
            classification = ai_result.classification
            reason = ai_result.reason
            provider = ai_result.provider
        except Exception:  # noqa: BLE001
            logger.exception("AI moderation failed; allowing comment")
            return

    if action == "hide":
        brand = await db.get(Brand, brand_id)
        brand_settings = (brand.settings or {}) if brand else {}
        if brand and brand.is_demo:
            # Demo: mark hidden locally — never call Meta
            hide_result = {"status": "demo_local", "reason": "Demo brand — comment hidden locally only"}
        elif brand and brand_settings.get("poc_simulated"):
            hide_result = {
                "status": "poc_local",
                "reason": "POC simulated — comment hidden locally only (Meta not connected)",
            }
        elif msg.external_id:
            hide_result = await hide_comment(db, brand_id, msg.external_id, conv.platform)
        else:
            hide_result = {"status": "local_only"}
        msg.is_hidden_comment = True
        msg.classification = classification or "spam_hidden"
        msg.meta = {
            **(msg.meta or {}),
            "moderation": {
                "action": "hide",
                "provider": provider,
                "reason": reason,
                "hide_result": hide_result,
            },
        }
        await db.flush()
        await log_activity(
            db,
            action="comment_hidden",
            message=f"Comment hidden ({provider}): {reason}",
            category=ActivityCategory.automation,
            brand_id=brand_id,
            meta={"conversation_id": str(conv.id), "message_id": str(msg.id)},
        )
    elif action == "escalate":
        msg.classification = classification or "moderation_escalate"
        msg.meta = {
            **(msg.meta or {}),
            "moderation": {"action": "escalate", "provider": provider, "reason": reason},
        }
        await db.flush()
        await log_activity(
            db,
            action="comment_moderation_escalate",
            message=f"Comment flagged for human review ({provider}): {reason}",
            category=ActivityCategory.escalation,
            brand_id=brand_id,
            meta={"conversation_id": str(conv.id), "message_id": str(msg.id)},
        )
