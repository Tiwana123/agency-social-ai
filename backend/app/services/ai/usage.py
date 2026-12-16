"""In-process free-tier usage tracking for AI providers (no paid billing)."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass
class UsageSnapshot:
    requests_last_minute: int
    requests_today: int
    last_error: str | None
    rate_limited: bool
    retry_after_seconds: int
    provider_limit_kind: str | None  # rpm | rpd | tpm | local | unknown
    provider_limit_detail: str | None
    last_provider_headers: dict[str, str]


class AIUsageTracker:
    """Thread-safe sliding-window counters for free-tier protection."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._minute_events: deque[float] = deque()
        self._day_events: deque[float] = deque()
        self._last_error: str | None = None
        self._rate_limited_until: float = 0.0
        self._provider_limit_kind: str | None = None
        self._provider_limit_detail: str | None = None
        self._last_provider_headers: dict[str, str] = {}

    def _prune(self, now: float) -> None:
        while self._minute_events and now - self._minute_events[0] > 60.0:
            self._minute_events.popleft()
        while self._day_events and now - self._day_events[0] > 86400.0:
            self._day_events.popleft()

    def snapshot(self) -> UsageSnapshot:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            retry = 0
            if now < self._rate_limited_until:
                retry = int(self._rate_limited_until - now) + 1
            return UsageSnapshot(
                requests_last_minute=len(self._minute_events),
                requests_today=len(self._day_events),
                last_error=self._last_error,
                rate_limited=now < self._rate_limited_until,
                retry_after_seconds=retry,
                provider_limit_kind=self._provider_limit_kind,
                provider_limit_detail=self._provider_limit_detail,
                last_provider_headers=dict(self._last_provider_headers),
            )

    def can_request(self, max_per_minute: int) -> tuple[bool, str]:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            if now < self._rate_limited_until:
                wait = int(self._rate_limited_until - now) + 1
                kind = self._provider_limit_kind or "provider"
                detail = self._provider_limit_detail or "Rate limited"
                return False, f"{detail} Retry in ~{wait}s ({kind})."
            if max_per_minute > 0 and len(self._minute_events) >= max_per_minute:
                return (
                    False,
                    f"Local free-tier cap reached ({max_per_minute}/min). "
                    "Wait a minute, then retry — answers are not invented offline.",
                )
            return True, ""

    def record_success(self, headers: dict[str, str] | None = None) -> None:
        now = time.monotonic()
        with self._lock:
            self._minute_events.append(now)
            self._day_events.append(now)
            self._last_error = None
            if headers:
                self._last_provider_headers = {
                    k: v for k, v in headers.items() if "ratelimit" in k.lower() or k.lower() == "retry-after"
                }

    def record_rate_limit(
        self,
        retry_after_seconds: float = 60.0,
        *,
        kind: str | None = None,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            self._minute_events.append(now)
            self._day_events.append(now)
            self._rate_limited_until = max(
                self._rate_limited_until, now + max(1.0, retry_after_seconds)
            )
            self._last_error = "provider_rate_limited"
            self._provider_limit_kind = kind or "unknown"
            self._provider_limit_detail = detail or "AI provider rate limit (free tier)."
            if headers:
                self._last_provider_headers = {
                    k: v
                    for k, v in headers.items()
                    if "ratelimit" in k.lower() or k.lower() == "retry-after"
                }

    def record_error(self, reason: str) -> None:
        with self._lock:
            self._last_error = reason[:500]

    def reset(self) -> None:
        with self._lock:
            self._minute_events.clear()
            self._day_events.clear()
            self._last_error = None
            self._rate_limited_until = 0.0
            self._provider_limit_kind = None
            self._provider_limit_detail = None
            self._last_provider_headers = {}


# Backward-compatible primary tracker (historically shared / Groq).
usage_tracker = AIUsageTracker()

_TRACKERS: dict[str, AIUsageTracker] = {
    "groq": usage_tracker,
    "default": usage_tracker,
    "xai": usage_tracker,
    "openai_compatible": usage_tracker,
}
_TRACKERS_LOCK = threading.Lock()


def tracker_for(provider: str) -> AIUsageTracker:
    """Per-provider tracker so a Groq cooldown does not block Gemini fallback."""
    key = (provider or "default").strip().lower() or "default"
    with _TRACKERS_LOCK:
        if key not in _TRACKERS:
            _TRACKERS[key] = AIUsageTracker()
        return _TRACKERS[key]


def reset_all_trackers() -> None:
    with _TRACKERS_LOCK:
        seen: set[int] = set()
        for tracker in _TRACKERS.values():
            if id(tracker) in seen:
                continue
            seen.add(id(tracker))
            tracker.reset()
        if id(usage_tracker) not in seen:
            usage_tracker.reset()


def parse_groq_rate_limit(
    status_code: int,
    headers: Any,
    body: dict[str, Any] | None,
) -> tuple[float, str, str]:
    """Extract retry-after + human detail from a provider 429 response (Groq/Gemini)."""
    del status_code  # reserved for future provider-specific branches
    header_map = {str(k).lower(): str(v) for k, v in dict(headers).items()}
    retry_after = float(header_map.get("retry-after") or 60)
    message = ""
    if isinstance(body, dict):
        err = body.get("error") or {}
        if isinstance(err, dict):
            message = str(err.get("message") or "")
        elif isinstance(err, str):
            message = err

    kind = "unknown"
    lower = message.lower()
    if "per day" in lower or "rpd" in lower:
        kind = "rpd"
    elif "per minute" in lower and "token" in lower:
        kind = "tpm"
    elif "per minute" in lower or "rpm" in lower:
        kind = "rpm"
    elif "token" in lower:
        kind = "tpm"
    elif "quota" in lower:
        kind = "rpd"

    detail = message or "AI provider rate limit (free tier). Message kept for human handling."
    # Prefer explicit remaining hints from headers when present
    remaining = header_map.get("x-ratelimit-remaining-requests")
    limit = header_map.get("x-ratelimit-limit-requests")
    if remaining is not None and limit is not None and kind in {"rpd", "rpm", "unknown"}:
        detail = f"{detail} (remaining requests {remaining}/{limit})"
    return retry_after, kind, detail
