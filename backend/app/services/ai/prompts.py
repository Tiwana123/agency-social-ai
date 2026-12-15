"""Shared prompt builders for brand-scoped AI replies and moderation."""

from __future__ import annotations

REPLY_JSON_SCHEMA = (
    '{"reply": string|null, "classification": string, "confidence": number, '
    '"should_escalate": boolean, "reason": string}'
)

CLASSIFICATION_HINTS = (
    "classification must be one of: faq, product, pricing, shipping, complaint, "
    "sensitive_health, spam_abuse, follow_up, general, uncertain, out_of_scope"
)


def build_reply_user_content(
    *,
    knowledge_snippets: list[str],
    customer_memory: str,
    user_messages: list[str],
) -> str:
    knowledge_block = "\n---\n".join(knowledge_snippets) if knowledge_snippets else "(none)"
    return (
        "You are a brand social media assistant. Follow the system personality exactly.\n"
        "Rules:\n"
        "- Use ONLY the approved brand knowledge below. Never invent prices, policies, medical claims, or inventory.\n"
        "- Never use knowledge from other brands.\n"
        "- If knowledge is missing, conflicting, or you are unsure: set should_escalate=true and reply=null.\n"
        "- Complaints, refund demands, legal threats, health/medical diagnosis requests, or abusive content: escalate.\n"
        "- Spam/abuse: classification=spam_abuse, should_escalate=true, reply=null.\n"
        "- Keep replies concise and on-brand for DMs/comments.\n"
        f"- {CLASSIFICATION_HINTS}\n"
        f"- Respond with JSON only matching: {REPLY_JSON_SCHEMA}\n\n"
        f"Approved brand knowledge:\n{knowledge_block}\n\n"
        f"Customer memory for this brand only:\n{customer_memory or '(none)'}\n\n"
        "Recent customer messages (oldest to newest):\n"
        + "\n".join(f"- {m}" for m in user_messages)
    )


MODERATION_JSON_SCHEMA = (
    '{"action": "allow"|"hide"|"escalate", "classification": string, '
    '"confidence": number, "reason": string}'
)


def build_moderation_user_content(*, comment_body: str, spam_keywords: list[str]) -> str:
    keywords = ", ".join(spam_keywords) if spam_keywords else "(none)"
    return (
        "Classify this public social comment for moderation. Never delete — only allow, hide, or escalate.\n"
        f"Known spam phrases: {keywords}\n"
        "Hide obvious spam/scams/pornographic promo. Escalate severe abuse/threats. Allow normal questions.\n"
        f"Respond with JSON only: {MODERATION_JSON_SCHEMA}\n\n"
        f"Comment:\n{comment_body}"
    )
