from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import (
    AIPersonality,
    ActivityCategory,
    Brand,
    BrandAutomationSettings,
    BrandStatus,
    Conversation,
    CustomerMemory,
    Escalation,
    EscalationStatus,
    GlobalSettings,
    KnowledgeApproval,
    KnowledgeItem,
    KnowledgeType,
    Message,
    MessageChannel,
    MessageDirection,
    MessageSender,
)
from app.services.activity import log_activity
from app.services.ai import get_ai_adapter
from app.services.quality import evaluate_ai_reply
from app.services.email import send_escalation_email
from app.services.meta_send import send_outbound_message

logger = logging.getLogger(__name__)


def _delivery_label(send_result: dict) -> str:
    status = str(send_result.get("status") or "")
    if status == "demo_local":
        return "AI reply stored locally (demo brand — Meta not called)"
    if status == "poc_local":
        return "AI reply stored locally (POC — Meta not connected)"
    if status in {"queued_local", "unsupported_channel"}:
        return f"AI reply stored locally — not sent to Meta ({send_result.get('reason') or status})"
    if status in {"sent", "sent_public_reply", "sent_private_reply"}:
        return "Delivered via Meta"
    if status == "error":
        return f"Meta send error — reply kept in inbox ({send_result.get('error')})"
    return f"Delivery status: {status or 'unknown'}"


def _rank_knowledge(
    knowledge_items: list[KnowledgeItem], inbound: list[str], *, limit: int = 14
) -> list[KnowledgeItem]:
    """Brand-scoped retrieval: rank approved knowledge by overlap with recent customer text."""
    import re

    query = " ".join(inbound[-6:]).lower()
    q_words = set(re.findall(r"[a-z0-9%]{3,}", query))
    scored: list[tuple[float, KnowledgeItem]] = []
    for item in knowledge_items:
        blob = f"{item.title} {item.content}".lower()
        words = set(re.findall(r"[a-z0-9%]{3,}", blob))
        overlap = len(q_words & words) / max(len(q_words), 1)
        # Always keep conflict/policy safety docs discoverable
        boost = 0.15 if item.conflict_flag else 0.0
        if item.knowledge_type in {KnowledgeType.policy} and any(
            w in query for w in ("return", "refund", "ship", "deliver", "order", "track")
        ):
            boost += 0.2
        scored.append((overlap + boost, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [it for score, it in scored[:limit] if score > 0 or it.conflict_flag]
    if not selected:
        selected = [it for _, it in scored[: min(8, limit)]]
    return selected[:limit]


def _select_knowledge_snippets(
    knowledge_items: list[KnowledgeItem], inbound: list[str], *, limit: int = 14
) -> list[str]:
    selected = _rank_knowledge(knowledge_items, inbound, limit=limit)
    return [f"{k.title}: {k.content[:1500]}" for k in selected]


def _knowledge_used_payload(selected: list[KnowledgeItem]) -> list[dict]:
    return [
        {
            "id": str(k.id),
            "title": k.title,
            "knowledge_type": k.knowledge_type.value,
            "excerpt": k.content[:400],
            "source_url": k.source_url,
            "conflict_flag": k.conflict_flag,
        }
        for k in selected
    ]


def _intent_for_channel(channel: MessageChannel, *, escalated: bool) -> str:
    if escalated:
        return "escalate_holding"
    if channel in (MessageChannel.ig_dm, MessageChannel.fb_messenger):
        return "private_dm"
    if channel in (MessageChannel.ig_comment, MessageChannel.fb_comment):
        return "public_comment"
    return "none"


async def process_conversation(
    db: AsyncSession, conversation_id: str, *, force: bool = False
) -> dict:
    """Run brand-scoped AI automation for one conversation.

    Incoming messages are never deleted. On AI failure / rate limit / uncertainty we
    escalate and keep the thread for humans.
    """
    settings = get_settings()
    conv_uuid = uuid.UUID(conversation_id)
    result = await db.execute(
        select(Conversation)
        .where(Conversation.id == conv_uuid)
        .options(selectinload(Conversation.messages))
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        return {"status": "missing"}

    now = datetime.now(timezone.utc)
    if not force and conv.grouping_deadline:
        deadline = conv.grouping_deadline
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if now < deadline:
            return {"status": "waiting_grouping"}

    if conv.human_takeover or conv.automation_paused:
        return {"status": "human_takeover"}

    global_row = await db.get(GlobalSettings, 1)
    if global_row and (global_row.emergency_shutdown or not global_row.global_automation_enabled):
        return {"status": "global_shutdown"}

    brand = await db.get(Brand, conv.brand_id)
    if brand is None or brand.status == BrandStatus.paused:
        return {"status": "brand_paused"}

    auto_result = await db.execute(
        select(BrandAutomationSettings).where(BrandAutomationSettings.brand_id == conv.brand_id)
    )
    auto = auto_result.scalar_one_or_none()
    if not auto or not auto.automation_enabled:
        return {"status": "automation_disabled"}

    is_comment = conv.channel in (MessageChannel.fb_comment, MessageChannel.ig_comment)
    is_dm = conv.channel in (MessageChannel.fb_messenger, MessageChannel.ig_dm)
    if is_dm and not auto.reply_to_dms:
        return {"status": "dms_disabled"}
    if is_comment and not auto.reply_to_comments:
        return {"status": "comments_disabled"}

    if is_comment and auto.keyword_comment_to_dm and auto.comment_keywords:
        last_in = _latest_inbound(conv)
        if last_in:
            body_l = last_in.body.lower()
            if any(str(k).lower() in body_l for k in auto.comment_keywords):
                await log_activity(
                    db,
                    action="comment_keyword_match",
                    message="Comment matched keyword for comment-to-DM flow",
                    category=ActivityCategory.automation,
                    brand_id=conv.brand_id,
                    meta={"conversation_id": str(conv.id)},
                )

    # Brand-isolated knowledge only — never cross brands
    knowledge_q = await db.execute(
        select(KnowledgeItem).where(
            KnowledgeItem.brand_id == conv.brand_id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    knowledge_items = list(knowledge_q.scalars().all())

    personality_q = await db.execute(
        select(AIPersonality).where(AIPersonality.brand_id == conv.brand_id)
    )
    personality = personality_q.scalar_one_or_none()

    memory_q = await db.execute(
        select(CustomerMemory).where(
            CustomerMemory.brand_id == conv.brand_id,
            CustomerMemory.customer_key == conv.customer_key,
        )
    )
    memory = memory_q.scalar_one_or_none()

    system_prompt = _build_system_prompt(brand, personality)
    inbound = [m.body for m in conv.messages if m.direction == MessageDirection.inbound][-8:]
    selected_knowledge = _rank_knowledge(knowledge_items, inbound)
    snippets = [f"{k.title}: {k.content[:1500]}" for k in selected_knowledge]
    knowledge_used = _knowledge_used_payload(selected_knowledge)
    simulated = bool(brand and ((brand.settings or {}).get("poc_simulated") or brand.is_demo))

    # Specific order-ID questions cannot be looked up yet — prefer human handling
    import re as _re

    order_id_question = any(
        _re.search(r"\border\b.*(#|[a-z]{0,4}-?\d{3,})", m, flags=_re.I) for m in inbound[-3:]
    )

    adapter = get_ai_adapter()
    result_ai = await adapter.generate_reply(
        system_prompt=system_prompt,
        user_messages=inbound,
        knowledge_snippets=snippets,
        customer_memory=(memory.summary if memory else ""),
    )

    quality = evaluate_ai_reply(
        reply=result_ai.reply,
        classification=result_ai.classification,
        confidence=result_ai.confidence,
        knowledge_used=knowledge_used,
        should_escalate=result_ai.should_escalate or not result_ai.reply,
    )
    ai_meta = {
        "ai": result_ai.raw,
        "provider": result_ai.provider,
        "model": result_ai.model,
        "classification": result_ai.classification,
        "confidence": result_ai.confidence,
        "reason": result_ai.reason,
        "should_escalate": result_ai.should_escalate,
        "knowledge_used": knowledge_used,
        "quality": quality,
        "simulated": simulated,
    }

    force_escalate_classes = {
        "complaint",
        "sensitive_health",
        "spam_abuse",
        "rate_limited",
        "provider_error",
        "timeout",
        "error",
    }
    must_escalate = (
        result_ai.should_escalate
        or not result_ai.reply
        or result_ai.classification in force_escalate_classes
        or order_id_question
    )
    if must_escalate:
        if order_id_question and not result_ai.should_escalate:
            result_ai.should_escalate = True
            result_ai.reply = None
            result_ai.classification = result_ai.classification or "order_status"
            result_ai.reason = (
                result_ai.reason
                or "Specific order lookup is not available in POC — escalate to human"
            )
        if result_ai.classification in force_escalate_classes and not result_ai.should_escalate:
            result_ai.should_escalate = True
            result_ai.reply = None
            if not result_ai.reason:
                result_ai.reason = f"Forced escalation for classification={result_ai.classification}"
        holding = auto.holding_message
        send_result = await send_outbound_message(db, conv, holding)
        delivery = _delivery_label(send_result)
        hold_msg = Message(
            brand_id=conv.brand_id,
            conversation_id=conv.id,
            external_id=send_result.get("external_id"),
            direction=MessageDirection.outbound,
            sender=MessageSender.system,
            channel=conv.channel,
            body=holding,
            classification=result_ai.classification,
            confidence=result_ai.confidence,
            meta={
                **ai_meta,
                "send": send_result,
                "holding": True,
                "delivery_label": delivery,
                "delivery_intent": _intent_for_channel(conv.channel, escalated=True),
            },
        )
        db.add(hold_msg)
        esc = Escalation(
            brand_id=conv.brand_id,
            conversation_id=conv.id,
            status=EscalationStatus.open,
            reason=result_ai.reason or "AI uncertain or unsafe to reply",
            priority="high"
            if result_ai.classification in {"complaint", "sensitive_health", "spam_abuse", "rate_limited"}
            else "normal",
            meta={
                "classification": result_ai.classification,
                "confidence": result_ai.confidence,
                "provider": result_ai.provider,
            },
        )
        db.add(esc)
        await db.flush()
        notified = await send_escalation_email(brand.name if brand else "Brand", esc.reason, str(conv.id))
        esc.email_notified = notified
        conv.is_unanswered = True
        await log_activity(
            db,
            action="escalated",
            message=f"Escalated ({result_ai.provider}): {esc.reason}",
            category=ActivityCategory.escalation,
            brand_id=conv.brand_id,
            meta={
                "conversation_id": str(conv.id),
                "provider": result_ai.provider,
                "classification": result_ai.classification,
            },
        )
        outcome_kind = (
            "rate_limited"
            if result_ai.classification == "rate_limited"
            else "escalated"
        )
        return {
            "status": "escalated",
            "outcome_kind": outcome_kind,
            "reason": esc.reason,
            "provider": result_ai.provider,
            "model": result_ai.model,
            "classification": result_ai.classification,
            "confidence": result_ai.confidence,
            "delivery_label": delivery,
            "delivery_status": send_result.get("status"),
            "delivery_intent": _intent_for_channel(conv.channel, escalated=True),
            "holding_message": holding,
            "reply": None,
            "knowledge_used": knowledge_used,
            "simulated": simulated,
            "meta_called": False if simulated else send_result.get("status") not in {
                "poc_local",
                "demo_local",
                "queued_local",
            },
            "channel": conv.channel.value,
        }

    send_result = await send_outbound_message(db, conv, result_ai.reply)
    delivery = _delivery_label(send_result)
    out = Message(
        brand_id=conv.brand_id,
        conversation_id=conv.id,
        external_id=send_result.get("external_id"),
        direction=MessageDirection.outbound,
        sender=MessageSender.ai,
        channel=conv.channel,
        body=result_ai.reply,
        classification=result_ai.classification,
        confidence=result_ai.confidence,
        meta={
            **ai_meta,
            "send": send_result,
            "delivery_label": delivery,
            "delivery_intent": _intent_for_channel(conv.channel, escalated=False),
        },
    )
    db.add(out)
    conv.is_unanswered = False
    conv.is_unread = False
    await _update_memory(db, conv, inbound, result_ai.reply)
    await db.flush()
    await log_activity(
        db,
        action="ai_replied",
        message=f"AI replied via {result_ai.provider} ({delivery})",
        category=ActivityCategory.automation,
        brand_id=conv.brand_id,
        meta={
            "conversation_id": str(conv.id),
            "confidence": result_ai.confidence,
            "provider": result_ai.provider,
            "model": result_ai.model,
            "delivery": send_result.get("status"),
        },
    )
    return {
        "status": "replied",
        "outcome_kind": "ai_reply",
        "confidence": result_ai.confidence,
        "provider": result_ai.provider,
        "model": result_ai.model,
        "classification": result_ai.classification,
        "reason": result_ai.reason,
        "delivery_label": delivery,
        "delivery_status": send_result.get("status"),
        "delivery_intent": _intent_for_channel(conv.channel, escalated=False),
        "reply": result_ai.reply,
        "knowledge_used": knowledge_used,
        "threshold": settings.ai_confidence_threshold,
        "simulated": simulated,
        "meta_called": False if simulated else send_result.get("status")
        not in {"poc_local", "demo_local", "queued_local"},
        "channel": conv.channel.value,
    }


def _latest_inbound(conv: Conversation) -> Message | None:
    inbound = [m for m in conv.messages if m.direction == MessageDirection.inbound]
    return inbound[-1] if inbound else None


def _build_system_prompt(brand: Brand | None, personality: AIPersonality | None) -> str:
    name = brand.name if brand else "Brand"
    settings = (brand.settings or {}) if brand else {}
    demo_note = ""
    if brand and brand.is_demo:
        demo_note = (
            " This is a DEMO brand — never claim messages were sent on Meta/Facebook/Instagram."
        )
    elif settings.get("poc_simulated"):
        demo_note = (
            " This is a POC brand with simulated social delivery — Meta is not connected. "
            "Never claim messages were sent on Meta/Facebook/Instagram."
        )
    if personality is None:
        return (
            f"You represent {name} only. Be helpful and accurate. Never invent facts."
            f" Never use other brands' information.{demo_note}"
        )
    return (
        f"You are {personality.display_name} for {name} only.{demo_note}\n"
        f"Tone: {personality.tone}\n"
        f"Language: {personality.language}\n"
        f"Emoji policy: {personality.emoji_policy}\n"
        f"Guidelines: {personality.voice_guidelines}\n"
        f"Do: {personality.do_list}\n"
        f"Don't: {personality.dont_list}\n"
        f"{personality.system_prompt_extra}\n"
        "Only use approved brand knowledge for THIS brand. Escalate when uncertain. "
        "Never invent prices, policies, medical advice, or cross-brand facts."
    )


async def _update_memory(
    db: AsyncSession, conv: Conversation, inbound: list[str], reply: str
) -> None:
    result = await db.execute(
        select(CustomerMemory).where(
            CustomerMemory.brand_id == conv.brand_id,
            CustomerMemory.customer_key == conv.customer_key,
        )
    )
    memory = result.scalar_one_or_none()
    snippet = f"Customer: {' | '.join(inbound[-3:])}\nAssistant: {reply[:500]}"
    if memory is None:
        memory = CustomerMemory(
            brand_id=conv.brand_id,
            customer_key=conv.customer_key,
            summary=snippet,
            last_interaction_at=datetime.now(timezone.utc),
        )
        db.add(memory)
    else:
        memory.summary = (memory.summary + "\n" + snippet)[-4000:]
        memory.last_interaction_at = datetime.now(timezone.utc)
