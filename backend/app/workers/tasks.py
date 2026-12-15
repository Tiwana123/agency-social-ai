from __future__ import annotations

import logging

from sqlalchemy import select

from app.db.models import (
    BrandKnowledgeSource,
    KnowledgeItem,
    KnowledgeSourceKind,
    KnowledgeSourceStatus,
    SocialAccount,
)
from app.db.session import async_session_factory
from app.services.automation import process_conversation
from app.services.knowledge_sources import refresh_knowledge_item_from_url, sync_website_source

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
    """Refresh one URL-backed knowledge item. Changes require re-approval."""
    async with async_session_factory() as db:
        try:
            item = await db.get(KnowledgeItem, knowledge_item_id)
            if item is None or not item.source_url:
                return {"status": "skip"}
            result = await refresh_knowledge_item_from_url(db, item)
            await db.commit()
            return {**result, "brand_id": str(item.brand_id)}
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
    """Daily job: sync active website sources + refresh daily URL items.

    New/changed content is left unapproved or proposed — never auto-approved.
    Instagram / awaiting_meta sources are skipped (no fake extraction).
    """
    async with async_session_factory() as db:
        source_synced = 0
        source_skipped = 0
        items_touched = 0
        changed = 0

        sources = (
            await db.execute(
                select(BrandKnowledgeSource).where(
                    BrandKnowledgeSource.refresh_daily.is_(True),
                )
            )
        ).scalars().all()

        for source in sources:
            if (
                source.kind != KnowledgeSourceKind.website
                or source.status != KnowledgeSourceStatus.active
            ):
                source_skipped += 1
                continue
            try:
                result = await sync_website_source(db, source)
                source_synced += 1
                if result.get("status") == "ok":
                    changed += int(result.get("changed_needs_approval") or 0) + int(
                        result.get("created") or 0
                    )
            except Exception:  # noqa: BLE001
                logger.exception("Daily source sync failed for %s", source.id)

        items = (
            await db.execute(
                select(KnowledgeItem).where(KnowledgeItem.refresh_daily.is_(True))
            )
        ).scalars().all()
        for item in items:
            if not item.source_url:
                continue
            try:
                result = await refresh_knowledge_item_from_url(db, item)
                items_touched += 1
                if result.get("status") in {"created", "changed_needs_approval"}:
                    changed += 1
            except Exception:  # noqa: BLE001
                logger.exception("Daily refresh failed for %s", item.id)

        await db.commit()
        return {
            "sources_synced": source_synced,
            "sources_skipped": source_skipped,
            "items_refreshed": items_touched,
            "pending_approval_events": changed,
        }
