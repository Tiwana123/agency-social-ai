from __future__ import annotations

import logging

from arq import create_pool
from arq.connections import RedisSettings

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_pool = None


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_pool():
    global _pool
    if _pool is None:
        try:
            _pool = await create_pool(redis_settings())
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis unavailable for enqueue: %s", exc)
            _pool = False
    return _pool if _pool is not False else None


async def enqueue_automation(conversation_id: str) -> None:
    pool = await get_pool()
    if pool is None:
        logger.info("Skipping enqueue (no Redis); conversation=%s", conversation_id)
        return
    # Delay by grouping window so rapid messages batch
    defer = settings.ai_grouping_window_seconds
    await pool.enqueue_job("process_conversation_automation", conversation_id, _defer_by=defer)


async def enqueue_knowledge_refresh(knowledge_item_id: str) -> None:
    pool = await get_pool()
    if pool is None:
        return
    await pool.enqueue_job("refresh_knowledge_item", knowledge_item_id)


async def enqueue_token_refresh(account_id: str) -> None:
    pool = await get_pool()
    if pool is None:
        return
    await pool.enqueue_job("refresh_meta_token", account_id)
