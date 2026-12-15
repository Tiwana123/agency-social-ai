"""Heuristic demo AI — works without API keys using approved knowledge snippets only."""

from __future__ import annotations

import re

from app.core.config import get_settings
from app.services.ai.adapter import AIReplyResult

settings = get_settings()


class DemoAIAdapter:
    """Deterministic, knowledge-grounded replies for local/demo testing."""

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult:
        del system_prompt, customer_memory  # unused in heuristic path
        question = " ".join(user_messages[-3:]).strip()
        if not question:
            return AIReplyResult(
                reply=None,
                classification="empty",
                confidence=0.0,
                should_escalate=True,
                reason="No customer message",
                raw={"mode": "demo"},
            )

        if not knowledge_snippets:
            return AIReplyResult(
                reply=None,
                classification="no_knowledge",
                confidence=0.1,
                should_escalate=True,
                reason="No approved brand knowledge available",
                raw={"mode": "demo"},
            )

        q_words = set(re.findall(r"[a-z0-9]{3,}", question.lower()))
        best: tuple[float, str] | None = None
        for snip in knowledge_snippets:
            s_words = set(re.findall(r"[a-z0-9]{3,}", snip.lower()))
            if not s_words:
                continue
            overlap = len(q_words & s_words) / max(len(q_words), 1)
            if best is None or overlap > best[0]:
                best = (overlap, snip)

        if best is None or best[0] < 0.15:
            return AIReplyResult(
                reply=None,
                classification="uncertain",
                confidence=float(best[0] if best else 0.0),
                should_escalate=True,
                reason="Demo AI could not match approved knowledge confidently",
                raw={"mode": "demo", "overlap": best[0] if best else 0.0},
            )

        # Use knowledge body after "Title: " if present
        body = best[1]
        if ": " in body:
            title, rest = body.split(": ", 1)
            reply = f"{rest.strip()} (Re: {title.strip()})"
        else:
            reply = body.strip()

        confidence = min(0.95, 0.55 + best[0])
        if confidence < settings.ai_confidence_threshold:
            return AIReplyResult(
                reply=None,
                classification="low_confidence",
                confidence=confidence,
                should_escalate=True,
                reason="Demo AI match below confidence threshold",
                raw={"mode": "demo", "overlap": best[0]},
            )

        return AIReplyResult(
            reply=reply[:1500],
            classification="knowledge_match",
            confidence=confidence,
            should_escalate=False,
            reason="Matched approved knowledge (demo adapter)",
            raw={"mode": "demo", "overlap": best[0]},
        )
