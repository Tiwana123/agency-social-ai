"""Simple in-memory rate limiter suitable for single-node / free-tier deploys."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_buckets: dict[str, deque[float]] = defaultdict(deque)


def client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_x_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _client_key(request: Request, bucket: str) -> str:
    return f"{bucket}:{client_ip(request)}"


def check_rate_limit(request: Request, bucket: str, limit: int, window_seconds: int = 60) -> None:
    key = _client_key(request, bucket)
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


def auth_rate_limit(request: Request) -> None:
    settings = get_settings()
    check_rate_limit(request, "auth", settings.auth_rate_limit_per_minute)


def api_rate_limit(request: Request) -> None:
    settings = get_settings()
    # Skip health probes
    path = request.url.path
    if path in {"/health", "/api/system/health"}:
        return
    check_rate_limit(request, "api", settings.api_rate_limit_per_minute)
