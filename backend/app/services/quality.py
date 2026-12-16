"""Lightweight AI reply quality heuristics (no paid services)."""

from __future__ import annotations

import re
from typing import Any


def evaluate_ai_reply(
    *,
    reply: str | None,
    classification: str,
    confidence: float,
    knowledge_used: list[dict[str, Any]] | None,
    should_escalate: bool,
) -> dict[str, Any]:
    """Return a quality snapshot for dashboards and ops assistants.

    This is a heuristic checklist — not a second LLM judge.
    """
    flags: list[str] = []
    score = 1.0
    text = (reply or "").strip()

    if should_escalate or not text:
        return {
            "score": 1.0 if should_escalate else 0.2,
            "flags": ["intentional_escalate"] if should_escalate else ["escalated_or_empty"],
            "ok": True,
            "summary": "Escalation or empty reply path — human handling expected",
        }

    if confidence < 0.65:
        flags.append("low_confidence")
        score -= 0.25
    if len(text) < 12:
        flags.append("very_short")
        score -= 0.2
    if len(text) > 1200:
        flags.append("very_long")
        score -= 0.1
    if not knowledge_used:
        flags.append("no_knowledge_cited")
        score -= 0.35
    # Rough hallucination smell: currency amounts when knowledge lacked prices
    if re.search(r"(rs\.?|pkr|\$|usd)\s*\d", text, re.I):
        joined = " ".join(
            f"{(k or {}).get('title') or ''} {(k or {}).get('content') or ''}"
            for k in (knowledge_used or [])
        ).lower()
        if "price" not in joined and "rs" not in joined and "$" not in joined:
            flags.append("price_without_knowledge")
            score -= 0.4

    score = max(0.0, min(1.0, score))
    return {
        "score": round(score, 2),
        "flags": flags,
        "ok": score >= 0.55 and "price_without_knowledge" not in flags,
        "summary": (
            "Looks grounded"
            if not flags
            else f"Flags: {', '.join(flags)}"
        ),
    }
