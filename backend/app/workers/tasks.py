from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import KnowledgeItem, SocialAccount
from app.db.session import async_session_factory
from app.services.automation import process_conversation
from app.services.knowledge import extract_url_content

logger = logging.getLogger(__name__)


async def process_conversation_automation(ctx, conversation_id: str) -> dict:
    async with async_session_factory() as db:
        try:
            result = await process_conversation(db, conversation_id)
            await db.commit()
            return result
        except Exception:  # noqa: BLE001
            await db.rollback()
            logger.exception("Automation failed for %s", conversation_id)
            raise


async def refresh_knowledge_item(ctx, knowledge_item_id: str) -> dict:
    async with async_session_factory() as db:
        try:
            item = await db.get(KnowledgeItem, knowledge_item_id)
            if item is None or not item.source_url:
                return {"status": "skip"}
            # Brand isolation preserved: item already scoped; we only refresh its own URL
            content, title = await extract_url_content(item.source_url)
            item.content = content
            if title and not item.title:
                item.title = title
            item.last_refreshed_at = datetime.now(timezone.utc)
            await db.commit()
            return {"status": "refreshed", "brand_id": str(item.brand_id)}
        except Exception:  # noqa: BLE001
            await db.rollback()
            logger.exception("Knowledge refresh failed for %s", knowledge_item_id)
            raise


async def refresh_meta_token(ctx, account_id: str) -> dict:
    """Placeholder for scheduled long-lived token checks — logs status only."""
    async with async_session_factory() as db:
        account = await db.get(SocialAccount, account_id)
        if account is None:
            return {"status": "missing"}
        return {
            "status": "ok" if account.access_token_encrypted else "disconnected",
            "brand_id": str(account.brand_id),
            "platform": account.platform.value,
        }


async def daily_knowledge_refresh(ctx) -> dict:
    async with async_session_factory() as db:
        result = await db.execute(
            select(KnowledgeItem).where(KnowledgeItem.refresh_daily.is_(True))
        )
        items = list(result.scalars().all())
        refreshed = 0
        for item in items:
            if not item.source_url:
                continue
            try:
                content, _ = await extract_url_content(item.source_url)
                item.content = content
                item.last_refreshed_at = datetime.now(timezone.utc)
                refreshed += 1
            except Exception:  # noqa: BLE001
                logger.exception("Daily refresh failed for %s", item.id)
        await db.commit()
        return {"refreshed": refreshed}
