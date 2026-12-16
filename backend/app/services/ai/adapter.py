from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.services.ai.prompts import build_moderation_user_content, build_reply_user_content
from app.services.ai.usage import AIUsageTracker, parse_groq_rate_limit, tracker_for, usage_tracker

logger = logging.getLogger(__name__)

# Groq free-tier friendly defaults (override via AI_MODEL; verify with /models)
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
# Free-tier Gemini default (override via GEMINI_MODEL). No paid billing / auto-upgrade.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_OPENAI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
PROVIDER_BASES = {
    "groq": "https://api.groq.com/openai/v1",
    "xai": "https://api.x.ai/v1",
    "gemini": DEFAULT_GEMINI_OPENAI_BASE,
    "openai_compatible": "",
}

# Provider failures that are safe to retry on a configured fallback (once).
# Intentional model escalations (complaint, health, etc.) are NOT retried.
_FALLBACK_CLASSIFICATIONS = frozenset(
    {"rate_limited", "provider_error", "timeout", "error", "parse_error"}
)


@dataclass
class AIReplyResult:
    reply: str | None
    classification: str
    confidence: float
    should_escalate: bool
    reason: str
    raw: dict[str, Any] = field(default_factory=dict)
    provider: str = "unknown"
    model: str = ""
    delivery_note: str = ""


@dataclass
class AIModerationResult:
    action: str  # allow | hide | escalate
    classification: str
    confidence: float
    reason: str
    raw: dict[str, Any] = field(default_factory=dict)
    provider: str = "unknown"


class AIAdapter(Protocol):
    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult: ...

    async def moderate_comment(
        self,
        *,
        comment_body: str,
        spam_keywords: list[str],
    ) -> AIModerationResult: ...


def _parse_json_content(content: str) -> dict[str, Any]:
    content = content.strip()
    try:
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", content)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Model did not return JSON object")


class OpenAICompatibleAdapter:
    """OpenAI Chat Completions compatible client (Groq, Gemini OpenAI compat, xAI, etc.)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        provider: str,
        timeout_seconds: float,
        max_requests_per_minute: int,
        tracker: AIUsageTracker | None = None,
        missing_key_reason: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.provider = provider
        self.timeout_seconds = timeout_seconds
        self.max_requests_per_minute = max_requests_per_minute
        self.tracker = tracker or tracker_for(provider)
        self.missing_key_reason = missing_key_reason or "AI_API_KEY not configured"

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult:
        settings = get_settings()
        if not self.api_key:
            return AIReplyResult(
                reply=None,
                classification="error",
                confidence=0.0,
                should_escalate=True,
                reason=self.missing_key_reason,
                raw={},
                provider=self.provider,
                model=self.model,
            )

        allowed, limit_reason = self.tracker.can_request(self.max_requests_per_minute)
        if not allowed:
            self.tracker.record_error(limit_reason)
            return AIReplyResult(
                reply=None,
                classification="rate_limited",
                confidence=0.0,
                should_escalate=True,
                reason=limit_reason,
                raw={"rate_limited": True},
                provider=self.provider,
                model=self.model,
            )

        user_content = build_reply_user_content(
            knowledge_snippets=knowledge_snippets,
            customer_memory=customer_memory,
            user_messages=user_messages,
        )
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        return await self._chat_completion_as_reply(payload, settings.ai_confidence_threshold)

    async def moderate_comment(
        self,
        *,
        comment_body: str,
        spam_keywords: list[str],
    ) -> AIModerationResult:
        if not self.api_key:
            return AIModerationResult(
                action="escalate",
                classification="error",
                confidence=0.0,
                reason=self.missing_key_reason,
                provider=self.provider,
            )

        allowed, limit_reason = self.tracker.can_request(self.max_requests_per_minute)
        if not allowed:
            self.tracker.record_error(limit_reason)
            return AIModerationResult(
                action="escalate",
                classification="rate_limited",
                confidence=0.0,
                reason=limit_reason,
                raw={"rate_limited": True},
                provider=self.provider,
            )

        payload = {
            "model": self.model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You moderate public social comments for a brand. "
                        "Prefer hide for spam; escalate for threats/severe abuse; allow normal questions."
                    ),
                },
                {
                    "role": "user",
                    "content": build_moderation_user_content(
                        comment_body=comment_body, spam_keywords=spam_keywords
                    ),
                },
            ],
        }
        data, err = await self._post_chat(payload)
        if err:
            return AIModerationResult(
                action="escalate",
                classification=err["classification"],
                confidence=0.0,
                reason=err["reason"],
                raw=err.get("raw") or {},
                provider=self.provider,
            )
        try:
            content = data["choices"][0]["message"]["content"]
            parsed = _parse_json_content(content)
        except Exception as exc:  # noqa: BLE001
            self.tracker.record_error(str(exc))
            return AIModerationResult(
                action="escalate",
                classification="parse_error",
                confidence=0.0,
                reason=f"Moderation parse failure: {exc}",
                raw=data if isinstance(data, dict) else {},
                provider=self.provider,
            )

        action = str(parsed.get("action") or "escalate").lower()
        if action not in {"allow", "hide", "escalate"}:
            action = "escalate"
        return AIModerationResult(
            action=action,
            classification=str(parsed.get("classification") or "unknown"),
            confidence=float(parsed.get("confidence") or 0),
            reason=str(parsed.get("reason") or ""),
            raw=parsed,
            provider=self.provider,
        )

    async def _chat_completion_as_reply(
        self, payload: dict[str, Any], confidence_threshold: float
    ) -> AIReplyResult:
        data, err = await self._post_chat(payload)
        if err:
            return AIReplyResult(
                reply=None,
                classification=err["classification"],
                confidence=0.0,
                should_escalate=True,
                reason=err["reason"],
                raw=err.get("raw") or {},
                provider=self.provider,
                model=self.model,
            )
        try:
            content = data["choices"][0]["message"]["content"]
            parsed = _parse_json_content(content)
            confidence = float(parsed.get("confidence") or 0)
            should_escalate = bool(parsed.get("should_escalate")) or confidence < confidence_threshold
            reply = parsed.get("reply")
            if isinstance(reply, str):
                reply = reply.strip() or None
            else:
                reply = None
            if should_escalate:
                reply = None
            return AIReplyResult(
                reply=reply,
                classification=str(parsed.get("classification") or "unknown"),
                confidence=confidence,
                should_escalate=should_escalate,
                reason=str(parsed.get("reason") or ""),
                raw={
                    **parsed,
                    "usage": data.get("usage"),
                    "model": data.get("model") or self.model,
                },
                provider=self.provider,
                model=str(data.get("model") or self.model),
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("AI response parse failed")
            self.tracker.record_error(str(exc))
            return AIReplyResult(
                reply=None,
                classification="parse_error",
                confidence=0.0,
                should_escalate=True,
                reason=f"AI parse failure: {exc}",
                raw=data if isinstance(data, dict) else {},
                provider=self.provider,
                model=self.model,
            )

    async def _post_chat(
        self, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                try:
                    data = resp.json()
                except Exception:  # noqa: BLE001
                    data = {"raw_text": resp.text[:1000]}

                if resp.status_code == 429:
                    retry_after, kind, detail = parse_groq_rate_limit(
                        resp.status_code, resp.headers, data if isinstance(data, dict) else None
                    )
                    self.tracker.record_rate_limit(
                        retry_after,
                        kind=kind,
                        detail=detail,
                        headers=dict(resp.headers),
                    )
                    logger.warning(
                        "AI provider rate limited (429) provider=%s kind=%s retry=%s",
                        self.provider,
                        kind,
                        retry_after,
                    )
                    return None, {
                        "classification": "rate_limited",
                        "reason": detail,
                        "raw": {
                            **(data if isinstance(data, dict) else {}),
                            "rate_limit_kind": kind,
                            "retry_after_seconds": retry_after,
                        },
                    }

                if resp.status_code >= 400:
                    self.tracker.record_error(f"http_{resp.status_code}")
                    logger.error("AI provider error %s: %s", resp.status_code, data)
                    return None, {
                        "classification": "provider_error",
                        "reason": f"Provider error HTTP {resp.status_code}",
                        "raw": data if isinstance(data, dict) else {},
                    }

                self.tracker.record_success(dict(resp.headers))
                return data if isinstance(data, dict) else {"raw": data}, None
        except httpx.TimeoutException:
            self.tracker.record_error("timeout")
            logger.exception("AI provider timeout")
            return None, {
                "classification": "timeout",
                "reason": "AI provider timeout. Message kept for human handling.",
                "raw": {},
            }
        except Exception as exc:  # noqa: BLE001
            self.tracker.record_error(str(exc))
            logger.exception("AI generation failed")
            return None, {
                "classification": "error",
                "reason": f"AI failure: {exc}",
                "raw": {},
            }


class FailoverAIAdapter:
    """Try primary once; on provider failure, try fallback once. Never double-sends.

    Brand isolation, knowledge, personality, memory, and escalation policy stay upstream.
    This wrapper only swaps the model call — automation still persists a single outbound.
    """

    def __init__(self, primary: Any, fallback: Any) -> None:
        self.primary = primary
        self.fallback = fallback

    @staticmethod
    def _should_fallback_reply(result: AIReplyResult) -> bool:
        return result.classification in _FALLBACK_CLASSIFICATIONS

    @staticmethod
    def _should_fallback_moderation(result: AIModerationResult) -> bool:
        return result.classification in _FALLBACK_CLASSIFICATIONS

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult:
        primary_result = await self.primary.generate_reply(
            system_prompt=system_prompt,
            user_messages=user_messages,
            knowledge_snippets=knowledge_snippets,
            customer_memory=customer_memory,
        )
        if not self._should_fallback_reply(primary_result):
            return primary_result

        logger.warning(
            "Primary AI provider failed (%s: %s); trying fallback once",
            primary_result.provider,
            primary_result.classification,
        )
        fallback_result = await self.fallback.generate_reply(
            system_prompt=system_prompt,
            user_messages=user_messages,
            knowledge_snippets=knowledge_snippets,
            customer_memory=customer_memory,
        )
        fallback_result.raw = {
            **(fallback_result.raw or {}),
            "fallback_used": True,
            "primary_provider": primary_result.provider,
            "primary_classification": primary_result.classification,
            "primary_reason": primary_result.reason,
            "primary_model": primary_result.model,
        }
        if fallback_result.reason and "fallback" not in fallback_result.reason.lower():
            fallback_result.reason = (
                f"{fallback_result.reason} "
                f"(fallback from {primary_result.provider}: {primary_result.classification})"
            ).strip()
        return fallback_result

    async def moderate_comment(
        self,
        *,
        comment_body: str,
        spam_keywords: list[str],
    ) -> AIModerationResult:
        primary_result = await self.primary.moderate_comment(
            comment_body=comment_body,
            spam_keywords=spam_keywords,
        )
        if not self._should_fallback_moderation(primary_result):
            return primary_result

        logger.warning(
            "Primary moderation provider failed (%s: %s); trying fallback once",
            primary_result.provider,
            primary_result.classification,
        )
        fallback_result = await self.fallback.moderate_comment(
            comment_body=comment_body,
            spam_keywords=spam_keywords,
        )
        fallback_result.raw = {
            **(fallback_result.raw or {}),
            "fallback_used": True,
            "primary_provider": primary_result.provider,
            "primary_classification": primary_result.classification,
            "primary_reason": primary_result.reason,
        }
        return fallback_result


def _build_openai_compatible_adapter(provider: str) -> OpenAICompatibleAdapter:
    settings = get_settings()
    if provider == "gemini":
        base = (settings.gemini_base_url or DEFAULT_GEMINI_OPENAI_BASE).rstrip("/")
        model = (settings.gemini_model or "").strip() or DEFAULT_GEMINI_MODEL
        api_key = settings.gemini_api_key
        missing = "GEMINI_API_KEY not configured"
    else:
        base = settings.ai_base_url or PROVIDER_BASES.get(provider) or PROVIDER_BASES["groq"]
        if provider == "openai_compatible" and not settings.ai_base_url:
            base = PROVIDER_BASES["groq"]
        model = settings.ai_model.strip() or DEFAULT_GROQ_MODEL
        api_key = settings.ai_api_key
        missing = "AI_API_KEY not configured"

    return OpenAICompatibleAdapter(
        base_url=base,
        api_key=api_key,
        model=model,
        provider=provider,
        timeout_seconds=settings.ai_timeout_seconds,
        max_requests_per_minute=settings.ai_max_requests_per_minute,
        tracker=tracker_for(provider),
        missing_key_reason=missing,
    )


def fallback_available() -> bool:
    """True when a free-tier Gemini fallback key is configured and enabled."""
    settings = get_settings()
    if settings.ai_fallback_provider != "gemini":
        return False
    if settings.ai_provider == "gemini":
        return False
    return bool(settings.gemini_api_key.strip())


def get_ai_adapter() -> Any:
    """Return configured provider. Explicit AI_PROVIDER=demo uses local heuristics; otherwise live API.

    When AI_FALLBACK_PROVIDER=gemini and GEMINI_API_KEY is set, wraps primary with a one-shot
    failover so Groq rate limits/outages can use Gemini without duplicating customer messages.
    """
    from app.services.ai.demo_adapter import DemoAIAdapter

    settings = get_settings()
    if settings.ai_provider == "demo":
        return DemoAIAdapter()

    provider = settings.ai_provider
    primary = _build_openai_compatible_adapter(provider)

    if (
        settings.ai_fallback_provider == "gemini"
        and provider != "gemini"
        and settings.gemini_api_key.strip()
    ):
        fallback = _build_openai_compatible_adapter("gemini")
        return FailoverAIAdapter(primary, fallback)

    return primary


def primary_quota_blocked() -> bool:
    """Whether the primary provider's local/provider cooldown is active."""
    snap = usage_tracker.snapshot()
    # When primary is gemini, check gemini tracker
    settings = get_settings()
    if settings.ai_provider == "gemini":
        return tracker_for("gemini").snapshot().rate_limited
    return snap.rate_limited


def any_live_provider_available() -> tuple[bool, str]:
    """Whether at least one configured live provider can accept a request now."""
    settings = get_settings()
    if settings.ai_provider == "demo":
        return True, "demo"

    primary_tracker = tracker_for(settings.ai_provider if settings.ai_provider != "openai_compatible" else "groq")
    primary_snap = primary_tracker.snapshot()
    if not primary_snap.rate_limited:
        if settings.ai_provider == "gemini" and settings.gemini_api_key.strip():
            return True, "gemini"
        if settings.ai_provider != "gemini" and settings.ai_api_key.strip():
            return True, settings.ai_provider

    if fallback_available() and not tracker_for("gemini").snapshot().rate_limited:
        return True, "gemini"

    detail = primary_snap.provider_limit_detail or "AI quota unavailable"
    return False, detail
