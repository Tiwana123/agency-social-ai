from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import (
    ActivityCategory,
    Conversation,
    Message,
    MessageChannel,
    MessageDirection,
    MessageSender,
    SocialAccount,
    SocialPlatform,
)
from app.services.activity import log_activity
from app.services.moderation import maybe_moderate_comment
from app.services.queue import enqueue_automation

settings = get_settings()


async def resolve_brand_for_page(db: AsyncSession, page_id: str) -> SocialAccount | None:
    """Resolve a Meta page/IG id to exactly one social account.

    Global uniqueness on (platform, external_id) prevents cross-brand duplicates.
    If multiple rows still match (e.g. FB+IG sharing page_id), prefer exact
    external_id match, then connected status, then oldest.
    """
    import logging

    from app.db.models import AccountConnectionStatus

    logger = logging.getLogger(__name__)
    result = await db.execute(
        select(SocialAccount).where(
            (SocialAccount.page_id == page_id) | (SocialAccount.external_id == page_id)
        )
    )
    rows = list(result.scalars().all())
    if not rows:
        return None
    brand_ids = {r.brand_id for r in rows}
    if len(brand_ids) > 1:
        logger.error(
            "Ambiguous Meta page_id=%s mapped to multiple brands=%s — rejecting",
            page_id,
            [str(b) for b in brand_ids],
        )
        return None
    rows.sort(
        key=lambda r: (
            0 if r.external_id == page_id else 1,
            0 if r.status == AccountConnectionStatus.connected else 1,
            r.created_at or datetime.min.replace(tzinfo=timezone.utc),
        )
    )
    return rows[0]


async def upsert_conversation(
    db: AsyncSession,
    *,
    brand_id: uuid.UUID,
    platform: SocialPlatform,
    channel: MessageChannel,
    thread_id: str,
    customer_key: str,
    customer_name: str | None = None,
    customer_username: str | None = None,
) -> Conversation:
    result = await db.execute(
        select(Conversation).where(
            Conversation.brand_id == brand_id,
            Conversation.platform == platform,
            Conversation.external_thread_id == thread_id,
        )
    )
    conv = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if conv is None:
        conv = Conversation(
            brand_id=brand_id,
            platform=platform,
            channel=channel,
            external_thread_id=thread_id,
            customer_key=customer_key,
            customer_name=customer_name,
            customer_username=customer_username,
            last_message_at=now,
            last_customer_message_at=now,
            grouping_deadline=now
            + timedelta(seconds=settings.ai_grouping_window_seconds),
        )
        db.add(conv)
    else:
        conv.is_unread = True
        conv.is_unanswered = True
        conv.last_message_at = now
        conv.last_customer_message_at = now
        conv.grouping_deadline = now + timedelta(seconds=settings.ai_grouping_window_seconds)
        if customer_name:
            conv.customer_name = customer_name
        if customer_username:
            conv.customer_username = customer_username
    await db.flush()
    return conv


async def process_meta_webhook(db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    """Parse Meta webhook payload; brand-scoped ingest; enqueue automation."""
    processed = 0
    object_type = payload.get("object")
    for entry in payload.get("entry") or []:
        page_id = str(entry.get("id") or "")
        account = await resolve_brand_for_page(db, page_id) if page_id else None
        if account is None:
            # Unknown page — ignore (do not leak across brands)
            continue
        brand_id = account.brand_id

        # Messaging (Messenger / IG)
        for messaging in entry.get("messaging") or []:
            sender = (messaging.get("sender") or {}).get("id")
            message = messaging.get("message") or {}
            if not sender or message.get("is_echo"):
                continue
            text = message.get("text") or ""
            mid = message.get("mid")
            platform = (
                SocialPlatform.instagram
                if object_type == "instagram"
                else SocialPlatform.facebook
            )
            channel = (
                MessageChannel.ig_dm
                if platform == SocialPlatform.instagram
                else MessageChannel.fb_messenger
            )
            if mid:
                existing = await db.execute(
                    select(Message).where(
                        Message.brand_id == brand_id,
                        Message.external_id == str(mid),
                    )
                )
                if existing.scalar_one_or_none() is not None:
                    continue
            conv = await upsert_conversation(
                db,
                brand_id=brand_id,
                platform=platform,
                channel=channel,
                thread_id=str(sender),
                customer_key=str(sender),
            )
            msg = Message(
                brand_id=brand_id,
                conversation_id=conv.id,
                external_id=mid,
                direction=MessageDirection.inbound,
                sender=MessageSender.customer,
                channel=channel,
                body=text,
                meta={"raw": messaging},
            )
            db.add(msg)
            await db.flush()
            await enqueue_automation(str(conv.id))
            processed += 1

        # Feed comments (Facebook)
        for change in entry.get("changes") or []:
            field = change.get("field")
            value = change.get("value") or {}
            if field in ("feed", "comments") or value.get("item") == "comment":
                comment_id = str(value.get("comment_id") or value.get("id") or "")
                from_user = value.get("from") or {}
                text = value.get("message") or value.get("text") or ""
                if not comment_id or not text:
                    continue
                platform = SocialPlatform.facebook
                channel = MessageChannel.fb_comment
                if object_type == "instagram" or field == "comments":
                    if object_type == "instagram":
                        platform = SocialPlatform.instagram
                        channel = MessageChannel.ig_comment
                customer_key = str(from_user.get("id") or "unknown")
                existing = await db.execute(
                    select(Message).where(
                        Message.brand_id == brand_id,
                        Message.external_id == comment_id,
                    )
                )
                if existing.scalar_one_or_none() is not None:
                    continue
                conv = await upsert_conversation(
                    db,
                    brand_id=brand_id,
                    platform=platform,
                    channel=channel,
                    thread_id=comment_id,
                    customer_key=customer_key,
                    customer_name=from_user.get("name"),
                )
                msg = Message(
                    brand_id=brand_id,
                    conversation_id=conv.id,
                    external_id=comment_id,
                    direction=MessageDirection.inbound,
                    sender=MessageSender.customer,
                    channel=channel,
                    body=text,
                    meta={"raw": value},
                )
                db.add(msg)
                await db.flush()
                await maybe_moderate_comment(db, brand_id, conv, msg)
                await enqueue_automation(str(conv.id))
                processed += 1

    if processed:
        await log_activity(
            db,
            action="webhook_processed",
            message=f"Processed {processed} inbound event(s)",
            category=ActivityCategory.meta,
        )
    return {"processed": processed}
