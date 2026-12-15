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
    Message,
    MessageChannel,
    MessageDirection,
    MessageSender,
)
from app.services.activity import log_activity
from app.services.ai import get_ai_adapter
from app.services.email import send_escalation_email
from app.services.meta_send import send_outbound_message

logger = logging.getLogger(__name__)
settings = get_settings()


async def process_conversation(db: AsyncSession, conversation_id: str) -> dict:
    conv_uuid = uuid.UUID(conversation_id)
    result = await db.execute(
        select(Conversation)
        .where(Conversation.id == conv_uuid)
        .options(selectinload(Conversation.messages))
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        return {"status": "missing"}

    # Respect grouping window
    now = datetime.now(timezone.utc)
    if conv.grouping_deadline:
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

    # Keyword comment-to-DM: only escalate/log for now if keyword matches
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

    # Brand-isolated knowledge only
    knowledge_q = await db.execute(
        select(KnowledgeItem).where(
            KnowledgeItem.brand_id == conv.brand_id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    knowledge_items = list(knowledge_q.scalars().all())
    snippets = [f"{k.title}: {k.content[:1500]}" for k in knowledge_items[:12]]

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

    adapter = get_ai_adapter()
    result_ai = await adapter.generate_reply(
        system_prompt=system_prompt,
        user_messages=inbound,
        knowledge_snippets=snippets,
        customer_memory=(memory.summary if memory else ""),
    )

    if result_ai.should_escalate or not result_ai.reply:
        holding = auto.holding_message
        send_result = await send_outbound_message(db, conv, holding)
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
            meta={"ai": result_ai.raw, "send": send_result, "holding": True},
        )
        db.add(hold_msg)
        esc = Escalation(
            brand_id=conv.brand_id,
            conversation_id=conv.id,
            status=EscalationStatus.open,
            reason=result_ai.reason or "AI uncertain or unsafe to reply",
            priority="normal",
            meta={"classification": result_ai.classification, "confidence": result_ai.confidence},
        )
        db.add(esc)
        await db.flush()
        notified = await send_escalation_email(brand.name if brand else "Brand", esc.reason, str(conv.id))
        esc.email_notified = notified
        conv.is_unanswered = True
        await log_activity(
            db,
            action="escalated",
            message=f"Escalated: {esc.reason}",
            category=ActivityCategory.escalation,
            brand_id=conv.brand_id,
        )
        return {"status": "escalated", "reason": esc.reason}

    send_result = await send_outbound_message(db, conv, result_ai.reply)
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
        meta={"ai": result_ai.raw, "send": send_result},
    )
    db.add(out)
    conv.is_unanswered = False
    conv.is_unread = False
    await _update_memory(db, conv, inbound, result_ai.reply)
    await db.flush()
    await log_activity(
        db,
        action="ai_replied",
        message="AI sent automated reply",
        category=ActivityCategory.automation,
        brand_id=conv.brand_id,
        meta={"conversation_id": str(conv.id), "confidence": result_ai.confidence},
    )
    return {"status": "replied", "confidence": result_ai.confidence}


def _latest_inbound(conv: Conversation) -> Message | None:
    inbound = [m for m in conv.messages if m.direction == MessageDirection.inbound]
    return inbound[-1] if inbound else None


def _build_system_prompt(brand: Brand | None, personality: AIPersonality | None) -> str:
    name = brand.name if brand else "Brand"
    if personality is None:
        return f"You represent {name}. Be helpful and accurate. Never invent facts."
    return (
        f"You are {personality.display_name} for {name}.\n"
        f"Tone: {personality.tone}\n"
        f"Language: {personality.language}\n"
        f"Emoji policy: {personality.emoji_policy}\n"
        f"Guidelines: {personality.voice_guidelines}\n"
        f"Do: {personality.do_list}\n"
        f"Don't: {personality.dont_list}\n"
        f"{personality.system_prompt_extra}\n"
        "Only use approved brand knowledge. Escalate when uncertain."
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
