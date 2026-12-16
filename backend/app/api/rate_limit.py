"""Rate limiting — Redis-backed when available, in-memory fallback."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status
from redis.asyncio import from_url as redis_from_url

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_buckets: dict[str, deque[float]] = defaultdict(deque)
_redis = None
_redis_failed = False


def client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_x_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _client_key(request: Request, bucket: str) -> str:
    return f"{bucket}:{client_ip(request)}"


def _memory_check(key: str, limit: int, window_seconds: int) -> None:
    now = time.time()
    q = _buckets[key]
    while q and q[0] <= now - window_seconds:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    q.append(now)


async def _get_redis():
    global _redis, _redis_failed
    settings = get_settings()
    if not settings.rate_limit_use_redis or _redis_failed:
        return None
    if _redis is not None:
        return _redis
    try:
        _redis = redis_from_url(settings.redis_url, decode_responses=True)
        await _redis.ping()
        return _redis
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis rate-limit unavailable, using memory: %s", exc)
        _redis_failed = True
        _redis = None
        return None


async def check_rate_limit_async(
    request: Request, bucket: str, limit: int, window_seconds: int = 60
) -> None:
    key = f"rl:{_client_key(request, bucket)}"
    r = await _get_redis()
    if r is None:
        _memory_check(_client_key(request, bucket), limit, window_seconds)
        return
    try:
        # Sliding window via sorted set
        now = time.time()
        pipe = r.pipeline()
        pipe.zremrangebyscore(key, 0, now - window_seconds)
        pipe.zcard(key)
        pipe.zadd(key, {f"{now}:{id(request)}": now})
        pipe.expire(key, window_seconds + 1)
        results = await pipe.execute()
        count = int(results[1] or 0)
        if count >= limit:
            # remove the add we just did to avoid inflating
            await r.zremrangebyscore(key, now, now)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
            )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis rate-limit error, memory fallback: %s", exc)
        _memory_check(_client_key(request, bucket), limit, window_seconds)


def check_rate_limit(request: Request, bucket: str, limit: int, window_seconds: int = 60) -> None:
    """Sync wrapper used by Depends — prefers memory path; async middleware uses Redis."""
    _memory_check(_client_key(request, bucket), limit, window_seconds)


async def auth_rate_limit(request: Request) -> None:
    settings = get_settings()
    await check_rate_limit_async(request, "auth", settings.auth_rate_limit_per_minute)


async def api_rate_limit(request: Request) -> None:
    settings = get_settings()
    path = request.url.path
    if path in {"/health", "/api/system/health"}:
        return
    await check_rate_limit_async(request, "api", settings.api_rate_limit_per_minute)
