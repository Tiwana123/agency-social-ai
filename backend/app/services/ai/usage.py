"""In-process free-tier usage tracking for AI providers (no paid billing)."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass
class UsageSnapshot:
    requests_last_minute: int
    requests_today: int
    last_error: str | None
    rate_limited: bool


class AIUsageTracker:
    """Thread-safe sliding-window counters for free-tier protection."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._minute_events: deque[float] = deque()
        self._day_events: deque[float] = deque()
        self._last_error: str | None = None
        self._rate_limited_until: float = 0.0

    def _prune(self, now: float) -> None:
        while self._minute_events and now - self._minute_events[0] > 60.0:
            self._minute_events.popleft()
        while self._day_events and now - self._day_events[0] > 86400.0:
            self._day_events.popleft()

    def snapshot(self) -> UsageSnapshot:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            return UsageSnapshot(
                requests_last_minute=len(self._minute_events),
                requests_today=len(self._day_events),
                last_error=self._last_error,
                rate_limited=now < self._rate_limited_until,
            )

    def can_request(self, max_per_minute: int) -> tuple[bool, str]:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            if now < self._rate_limited_until:
                wait = int(self._rate_limited_until - now) + 1
                return False, f"Rate limited; retry in ~{wait}s"
            if max_per_minute > 0 and len(self._minute_events) >= max_per_minute:
                return False, f"Local free-tier cap reached ({max_per_minute}/min)"
            return True, ""

    def record_success(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._minute_events.append(now)
            self._day_events.append(now)
            self._last_error = None

    def record_rate_limit(self, retry_after_seconds: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            self._minute_events.append(now)
            self._day_events.append(now)
            self._rate_limited_until = max(
                self._rate_limited_until, now + max(1.0, retry_after_seconds)
            )
            self._last_error = "provider_rate_limited"

    def record_error(self, reason: str) -> None:
        with self._lock:
            self._last_error = reason[:500]

    def reset(self) -> None:
        with self._lock:
            self._minute_events.clear()
            self._day_events.clear()
            self._last_error = None
            self._rate_limited_until = 0.0


usage_tracker = AIUsageTracker()
