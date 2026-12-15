"""Heuristic demo AI — works without API keys using approved knowledge snippets only."""

from __future__ import annotations

import re

from app.core.config import get_settings
from app.services.ai.adapter import AIModerationResult, AIReplyResult

settings = get_settings()


class DemoAIAdapter:
    """Deterministic, knowledge-grounded replies for local/demo testing without a live key."""

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        user_messages: list[str],
        knowledge_snippets: list[str],
        customer_memory: str,
    ) -> AIReplyResult:
        del system_prompt  # personality already applied upstream; heuristic ignores tone
        question = " ".join(user_messages[-3:]).strip()
        memory_l = (customer_memory or "").lower()
        if not question:
            return AIReplyResult(
                reply=None,
                classification="empty",
                confidence=0.0,
                should_escalate=True,
                reason="No customer message",
                raw={"mode": "demo"},
                provider="demo",
                model="demo-heuristic",
            )

        q_lower = question.lower()
        if any(
            w in q_lower
            for w in ("lawsuit", "refund now", "terrible", "worst", "hate you", "scam")
        ):
            return AIReplyResult(
                reply=None,
                classification="complaint",
                confidence=0.9,
                should_escalate=True,
                reason="Complaint / negative feedback detected (demo)",
                raw={"mode": "demo"},
                provider="demo",
                model="demo-heuristic",
            )
        if any(
            w in q_lower
            for w in ("diagnos", "cancer", "prescription", "medical advice", "pregnant")
        ):
            return AIReplyResult(
                reply=None,
                classification="sensitive_health",
                confidence=0.95,
                should_escalate=True,
                reason="Sensitive health question — human review required (demo)",
                raw={"mode": "demo"},
                provider="demo",
                model="demo-heuristic",
            )
        if any(w in q_lower for w in ("buy followers", "crypto giveaway", "xxx", "nude")):
            return AIReplyResult(
                reply=None,
                classification="spam_abuse",
                confidence=0.99,
                should_escalate=True,
                reason="Spam/abuse detected (demo)",
                raw={"mode": "demo"},
                provider="demo",
                model="demo-heuristic",
            )

        if not knowledge_snippets:
            return AIReplyResult(
                reply=None,
                classification="no_knowledge",
                confidence=0.1,
                should_escalate=True,
                reason="No approved brand knowledge available",
                raw={"mode": "demo"},
                provider="demo",
                model="demo-heuristic",
            )

        q_words = set(re.findall(r"[a-z0-9]{3,}", q_lower))
        if memory_l:
            q_words |= set(re.findall(r"[a-z0-9]{3,}", memory_l))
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
                provider="demo",
                model="demo-heuristic",
            )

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
                provider="demo",
                model="demo-heuristic",
            )

        return AIReplyResult(
            reply=reply[:1500],
            classification="faq" if "faq" in body.lower() else "knowledge_match",
            confidence=confidence,
            should_escalate=False,
            reason="Matched approved knowledge (demo adapter — not a live LLM)",
            raw={"mode": "demo", "overlap": best[0]},
            provider="demo",
            model="demo-heuristic",
        )

    async def moderate_comment(
        self,
        *,
        comment_body: str,
        spam_keywords: list[str],
    ) -> AIModerationResult:
        body_l = (comment_body or "").lower()
        keywords = [str(k).lower() for k in spam_keywords] or [
            "buy followers",
            "crypto giveaway",
            "nude",
            "xxx",
        ]
        if any(k in body_l for k in keywords):
            return AIModerationResult(
                action="hide",
                classification="spam_hidden",
                confidence=0.95,
                reason="Matched spam keyword (demo)",
                raw={"mode": "demo"},
                provider="demo",
            )
        if any(w in body_l for w in ("kill yourself", "i will hurt", "bomb threat")):
            return AIModerationResult(
                action="escalate",
                classification="abuse",
                confidence=0.99,
                reason="Severe abuse (demo)",
                raw={"mode": "demo"},
                provider="demo",
            )
        return AIModerationResult(
            action="allow",
            classification="ok",
            confidence=0.7,
            reason="No spam match (demo)",
            raw={"mode": "demo"},
            provider="demo",
        )
