from arq.connections import RedisSettings
from arq.cron import cron

from app.core.config import get_settings
from app.workers.tasks import (
    daily_knowledge_refresh,
    process_conversation_automation,
    refresh_knowledge_item,
    refresh_meta_token,
)

settings = get_settings()


class WorkerSettings:
    functions = [
        process_conversation_automation,
        refresh_knowledge_item,
        refresh_meta_token,
        daily_knowledge_refresh,
    ]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_jobs = 10
    job_timeout = 600
    keep_result = 3600
    max_tries = 3
    # Daily knowledge refresh ~02:15 UTC (07:15 Asia/Karachi)
    cron_jobs = [cron(daily_knowledge_refresh, hour=2, minute=15)]
