from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


@dataclass
class AIReplyResult:
    reply: str | None
    classification: str
    confidence: float
    should_escalate: bool
    reason: str
    raw: dict[str, Any]


class AIAdapter(Protocol):
    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult: ...


PROVIDER_BASES = {
    "groq": "https://api.groq.com/openai/v1",
    "xai": "https://api.x.ai/v1",
    "openai_compatible": "",
}


class OpenAICompatibleAdapter:
    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult:
        if not self.api_key:
            return AIReplyResult(
                reply=None,
                classification="error",
                confidence=0.0,
                should_escalate=True,
                reason="AI_API_KEY not configured",
                raw={},
            )

        knowledge_block = "\n---\n".join(knowledge_snippets) if knowledge_snippets else "(none)"
        instruction = (
            "You are a brand social media assistant. Use ONLY the provided brand knowledge. "
            "Never invent policies, prices, or facts. If unsure, set should_escalate=true and reply null.\n"
            "Respond with JSON only: "
            '{"reply": string|null, "classification": string, "confidence": number, '
            '"should_escalate": boolean, "reason": string}'
        )
        user_content = (
            f"{instruction}\n\n"
            f"Brand knowledge:\n{knowledge_block}\n\n"
            f"Customer memory:\n{customer_memory or '(none)'}\n\n"
            f"Recent customer messages:\n" + "\n".join(f"- {m}" for m in user_messages)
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
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                data = resp.json()
                if resp.status_code >= 400:
                    logger.error("AI provider error: %s", data)
                    return AIReplyResult(
                        reply=None,
                        classification="provider_error",
                        confidence=0.0,
                        should_escalate=True,
                        reason=f"Provider error: {data}",
                        raw=data if isinstance(data, dict) else {},
                    )
                content = data["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                confidence = float(parsed.get("confidence") or 0)
                should_escalate = bool(parsed.get("should_escalate")) or confidence < settings.ai_confidence_threshold
                reply = parsed.get("reply")
                if should_escalate:
                    reply = None
                return AIReplyResult(
                    reply=reply,
                    classification=str(parsed.get("classification") or "unknown"),
                    confidence=confidence,
                    should_escalate=should_escalate,
                    reason=str(parsed.get("reason") or ""),
                    raw=parsed,
                )
        except Exception as exc:  # noqa: BLE001
            logger.exception("AI generation failed")
            return AIReplyResult(
                reply=None,
                classification="error",
                confidence=0.0,
                should_escalate=True,
                reason=f"AI failure: {exc}",
                raw={},
            )


def get_ai_adapter() -> OpenAICompatibleAdapter | Any:
    """Return live provider adapter when keyed; otherwise demo heuristic (no API required)."""
    from app.services.ai.demo_adapter import DemoAIAdapter

    if settings.ai_provider == "demo" or not settings.ai_api_key:
        return DemoAIAdapter()

    provider = settings.ai_provider
    base = settings.ai_base_url or PROVIDER_BASES.get(provider) or PROVIDER_BASES["groq"]
    if provider == "openai_compatible" and not settings.ai_base_url:
        base = PROVIDER_BASES["groq"]
    return OpenAICompatibleAdapter(
        base_url=base,
        api_key=settings.ai_api_key,
        model=settings.ai_model,
    )
