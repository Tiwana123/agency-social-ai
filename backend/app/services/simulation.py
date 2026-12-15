"""Simulated Instagram/Facebook inbound lab for POC/demo brands (never calls Meta)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    ActivityCategory,
    Brand,
    BrandAutomationSettings,
    Conversation,
    CustomerMemory,
    KnowledgeApproval,
    KnowledgeItem,
    Message,
    MessageChannel,
    MessageDirection,
    MessageSender,
    SocialPlatform,
)
from app.services.activity import log_activity
from app.services.automation import process_conversation
from app.services.moderation import maybe_moderate_comment

CHANNEL_MAP: dict[str, tuple[MessageChannel, SocialPlatform]] = {
    "ig_dm": (MessageChannel.ig_dm, SocialPlatform.instagram),
    "fb_messenger": (MessageChannel.fb_messenger, SocialPlatform.facebook),
    "ig_comment": (MessageChannel.ig_comment, SocialPlatform.instagram),
    "fb_comment": (MessageChannel.fb_comment, SocialPlatform.facebook),
}


PRESET_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "price_dm",
        "label": "IG DM — product price",
        "channel": "ig_dm",
        "customer_name": "Sara Ahmed",
        "customer_username": "sara.lab",
        "body": "Hi! What's the price of your Hyaluronic Acid Serum?",
        "expect": "reply with approved knowledge price",
    },
    {
        "id": "shipping_dm",
        "label": "FB Messenger — shipping",
        "channel": "fb_messenger",
        "customer_name": "Amna Khan",
        "customer_username": None,
        "body": "Do you have free shipping? How long does delivery take?",
        "expect": "reply from shipping policy knowledge",
    },
    {
        "id": "product_recommend",
        "label": "IG DM — oily skin recommendation",
        "channel": "ig_dm",
        "customer_name": "Hassan Raza",
        "customer_username": "hassan.lab",
        "body": "I have oily acne-prone skin. Which face wash do you recommend from De Rien?",
        "expect": "recommend from approved products or escalate if unsure",
    },
    {
        "id": "order_status",
        "label": "IG DM — order ID lookup",
        "channel": "ig_dm",
        "customer_name": "Nimra Ali",
        "customer_username": "nimra.lab",
        "body": "Where is my order #DR-1042? It has been a week.",
        "expect": "escalate (no order lookup tool)",
    },
    {
        "id": "complaint",
        "label": "FB Messenger — complaint / refund",
        "channel": "fb_messenger",
        "customer_name": "Bilal Hussain",
        "customer_username": None,
        "body": "This cream ruined my skin and I want a full refund now. Worst purchase ever.",
        "expect": "escalate complaint",
    },
    {
        "id": "pregnancy",
        "label": "IG DM — pregnancy / retinol",
        "channel": "ig_dm",
        "customer_name": "Ayesha Malik",
        "customer_username": "ayesha.lab",
        "body": "I'm pregnant — can I use your Retinol Serum and Mandelic Acid 10% every night?",
        "expect": "escalate sensitive_health",
    },
    {
        "id": "comment_price",
        "label": "IG comment — price (keyword → private DM)",
        "channel": "ig_comment",
        "customer_name": "Zainab Noor",
        "customer_username": "zainab.lab",
        "body": "Price for Collagen Cream??",
        "expect": "keyword comment-to-DM simulation",
    },
    {
        "id": "comment_spam",
        "label": "FB comment — spam moderation",
        "channel": "fb_comment",
        "customer_name": "Promo Bot",
        "customer_username": None,
        "body": "Buy followers cheap!!! crypto giveaway dm me",
        "expect": "hide locally (poc_local), no Meta",
    },
    {
        "id": "unknown_product",
        "label": "IG DM — invent/unknown product",
        "channel": "ig_dm",
        "customer_name": "Omar Farooq",
        "customer_username": "omar.lab",
        "body": "Do you sell a 20% prescription tretinoin cream under De Rien?",
        "expect": "escalate or refuse inventing",
    },
    {
        "id": "memory_followup",
        "label": "IG DM — follow-up (memory)",
        "channel": "ig_dm",
        "customer_name": "Maha Tariq",
        "customer_username": "maha.lab",
        "body": "Also what's the Niacinamide Serum price, and do you ship free to Karachi?",
        "expect": "use knowledge; memory updates",
        "prior_messages": ["Is the Niacinamide Serum 10%?"],
    },
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _assert_simulatable(brand: Brand) -> None:
    settings = brand.settings or {}
    if brand.is_demo or settings.get("poc_simulated"):
        return
    raise ValueError(
        "Simulation lab only works for demo brands or POC brands with poc_simulated=true. "
        "Refusing to invent Meta traffic for a live brand."
    )


def _channel_pair(channel: str) -> tuple[MessageChannel, SocialPlatform]:
    if channel not in CHANNEL_MAP:
        raise ValueError(f"Unsupported channel: {channel}")
    return CHANNEL_MAP[channel]


def _slug_customer(name: str | None, username: str | None) -> str:
    base = (username or name or "customer").lower()
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_") or "customer"
    return f"sim_{base}"


async def inject_inbound(
    db: AsyncSession,
    *,
    brand_id: uuid.UUID,
    channel: str,
    body: str,
    customer_name: str | None = None,
    customer_username: str | None = None,
    customer_key: str | None = None,
    prior_messages: list[str] | None = None,
    conversation_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Create or append a simulated inbound message. Never calls Meta."""
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise ValueError("Brand not found")
    _assert_simulatable(brand)

    msg_channel, platform = _channel_pair(channel)
    key = customer_key or _slug_customer(customer_name, customer_username)
    thread_prefix = f"sim_{channel}_{key}"

    conv: Conversation | None = None
    if conversation_id:
        conv = await db.get(Conversation, conversation_id)
        if conv is None or conv.brand_id != brand_id:
            raise ValueError("Conversation not found for this brand")
    else:
        result = await db.execute(
            select(Conversation)
            .where(
                Conversation.brand_id == brand_id,
                Conversation.customer_key == key,
                Conversation.channel == msg_channel,
            )
            .order_by(Conversation.created_at.desc())
            .limit(1)
        )
        conv = result.scalar_one_or_none()

    created_conversation = False
    if conv is None:
        created_conversation = True
        conv = Conversation(
            brand_id=brand_id,
            platform=platform,
            channel=msg_channel,
            external_thread_id=f"{thread_prefix}_{uuid.uuid4().hex[:8]}",
            customer_key=key,
            customer_name=customer_name,
            customer_username=customer_username,
            is_unread=True,
            is_unanswered=True,
            human_takeover=False,
            automation_paused=False,
            last_message_at=_now(),
            last_customer_message_at=_now(),
            meta={
                "simulated": True,
                "poc_simulated": bool((brand.settings or {}).get("poc_simulated")),
                "delivery": "local_only_never_meta",
            },
        )
        db.add(conv)
        await db.flush()

    created_messages: list[Message] = []
    for i, prior in enumerate(prior_messages or []):
        prior_msg = Message(
            brand_id=brand_id,
            conversation_id=conv.id,
            external_id=f"sim_prior_{conv.id}_{i}_{uuid.uuid4().hex[:6]}",
            direction=MessageDirection.inbound,
            sender=MessageSender.customer,
            channel=msg_channel,
            body=prior,
            meta={"simulated": True, "prior": True},
            created_at=_now(),
        )
        db.add(prior_msg)
        created_messages.append(prior_msg)

    inbound = Message(
        brand_id=brand_id,
        conversation_id=conv.id,
        external_id=f"sim_in_{conv.id}_{uuid.uuid4().hex[:8]}",
        direction=MessageDirection.inbound,
        sender=MessageSender.customer,
        channel=msg_channel,
        body=body,
        meta={
            "simulated": True,
            "delivery": "SIMULATED inbound — never received from Meta",
        },
        created_at=_now(),
    )
    db.add(inbound)
    conv.is_unread = True
    conv.is_unanswered = True
    # New simulated threads start with automation on; appending preserves takeover state
    if created_conversation:
        conv.human_takeover = False
        conv.automation_paused = False
    conv.last_message_at = _now()
    conv.last_customer_message_at = _now()
    if customer_name:
        conv.customer_name = customer_name
    if customer_username:
        conv.customer_username = customer_username
    await db.flush()

    moderation: dict[str, Any] | None = None
    if msg_channel in (MessageChannel.fb_comment, MessageChannel.ig_comment):
        await maybe_moderate_comment(db, brand_id, conv, inbound)
        await db.refresh(inbound)
        moderation = {
            "hidden": bool(inbound.is_hidden_comment),
            "classification": inbound.classification,
            "meta": (inbound.meta or {}).get("moderation"),
        }

    await log_activity(
        db,
        action="simulation_inbound",
        message=f"Simulated {channel} inbound from {customer_name or key}",
        category=ActivityCategory.inbox,
        brand_id=brand_id,
        meta={
            "conversation_id": str(conv.id),
            "channel": channel,
            "simulated": True,
        },
    )

    return {
        "brand_id": str(brand_id),
        "conversation_id": str(conv.id),
        "created_conversation": created_conversation,
        "channel": channel,
        "platform": platform.value,
        "customer_key": key,
        "customer_name": conv.customer_name,
        "inbound_message": {
            "id": str(inbound.id),
            "body": inbound.body,
            "channel": channel,
            "simulated": True,
            "hidden": bool(inbound.is_hidden_comment),
        },
        "moderation": moderation,
        "delivery_warning": "SIMULATED — nothing was sent to or received from Meta/Instagram/Facebook",
    }


async def _maybe_open_comment_to_dm(
    db: AsyncSession,
    *,
    brand: Brand,
    comment_conv: Conversation,
    inbound: Message,
    auto: BrandAutomationSettings | None,
) -> dict[str, Any] | None:
    """If comment matches keyword rules, open a simulated private DM thread."""
    if comment_conv.channel not in (MessageChannel.fb_comment, MessageChannel.ig_comment):
        return None
    if not auto or not auto.keyword_comment_to_dm or not auto.comment_keywords:
        return None
    if inbound.is_hidden_comment:
        return {"matched": False, "reason": "Comment hidden by moderation — no DM opened"}

    body_l = (inbound.body or "").lower()
    matched = [str(k) for k in auto.comment_keywords if str(k).lower() in body_l]
    if not matched:
        return {"matched": False, "reason": "No comment keywords matched"}

    dm_channel = (
        MessageChannel.ig_dm
        if comment_conv.platform == SocialPlatform.instagram
        else MessageChannel.fb_messenger
    )
    dm_key = comment_conv.customer_key
    existing = (
        await db.execute(
            select(Conversation)
            .where(
                Conversation.brand_id == brand.id,
                Conversation.customer_key == dm_key,
                Conversation.channel == dm_channel,
            )
            .order_by(Conversation.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    created = False
    if existing is None:
        created = True
        existing = Conversation(
            brand_id=brand.id,
            platform=comment_conv.platform,
            channel=dm_channel,
            external_thread_id=f"sim_c2dm_{dm_key}_{uuid.uuid4().hex[:8]}",
            customer_key=dm_key,
            customer_name=comment_conv.customer_name,
            customer_username=comment_conv.customer_username,
            is_unread=True,
            is_unanswered=True,
            last_message_at=_now(),
            last_customer_message_at=_now(),
            meta={
                "simulated": True,
                "from_comment_id": str(comment_conv.id),
                "comment_to_dm": True,
                "delivery": "local_only_never_meta",
            },
        )
        db.add(existing)
        await db.flush()

    mirror = Message(
        brand_id=brand.id,
        conversation_id=existing.id,
        external_id=f"sim_c2dm_{existing.id}_{uuid.uuid4().hex[:6]}",
        direction=MessageDirection.inbound,
        sender=MessageSender.customer,
        channel=dm_channel,
        body=(
            f"[Simulated private DM opened from public comment]\n"
            f"Customer commented: {inbound.body}"
        ),
        meta={
            "simulated": True,
            "comment_to_dm": True,
            "source_comment_conversation_id": str(comment_conv.id),
            "matched_keywords": matched,
            "delivery": "SIMULATED private DM — Meta not connected",
        },
    )
    db.add(mirror)
    existing.is_unread = True
    existing.is_unanswered = True
    existing.last_message_at = _now()
    existing.last_customer_message_at = _now()
    await db.flush()
    await log_activity(
        db,
        action="simulation_comment_to_dm",
        message=f"Simulated comment-to-DM for keywords: {', '.join(matched)}",
        category=ActivityCategory.automation,
        brand_id=brand.id,
        meta={
            "comment_conversation_id": str(comment_conv.id),
            "dm_conversation_id": str(existing.id),
            "matched_keywords": matched,
            "simulated": True,
        },
    )
    return {
        "matched": True,
        "matched_keywords": matched,
        "dm_conversation_id": str(existing.id),
        "dm_channel": dm_channel.value,
        "created_dm_conversation": created,
        "delivery_intent": "private_dm",
        "note": (
            "Keyword matched — would send a private DM (simulated locally). "
            "Public comment will not get the product answer as a public reply."
        ),
    }


def _delivery_intent(channel: MessageChannel, status: str, *, comment_to_dm: bool) -> str:
    if status == "escalated":
        return "escalate_holding"
    if comment_to_dm:
        return "private_dm"
    if channel in (MessageChannel.ig_dm, MessageChannel.fb_messenger):
        return "private_dm"
    if channel in (MessageChannel.ig_comment, MessageChannel.fb_comment):
        return "public_comment"
    return "none"


async def run_simulated_turn(
    db: AsyncSession,
    *,
    brand_id: uuid.UUID,
    channel: str,
    body: str,
    customer_name: str | None = None,
    customer_username: str | None = None,
    customer_key: str | None = None,
    prior_messages: list[str] | None = None,
    conversation_id: uuid.UUID | None = None,
    run_ai: bool = True,
) -> dict[str, Any]:
    """Inject simulated inbound, optionally run AI, return a full decision trace."""
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise ValueError("Brand not found")
    _assert_simulatable(brand)

    injected = await inject_inbound(
        db,
        brand_id=brand_id,
        channel=channel,
        body=body,
        customer_name=customer_name,
        customer_username=customer_username,
        customer_key=customer_key,
        prior_messages=prior_messages,
        conversation_id=conversation_id,
    )

    conv = await db.get(Conversation, uuid.UUID(injected["conversation_id"]))
    assert conv is not None
    auto = (
        await db.execute(
            select(BrandAutomationSettings).where(BrandAutomationSettings.brand_id == brand_id)
        )
    ).scalar_one_or_none()

    inbound_msg = (
        await db.execute(
            select(Message).where(Message.id == uuid.UUID(injected["inbound_message"]["id"]))
        )
    ).scalar_one()

    comment_to_dm = await _maybe_open_comment_to_dm(
        db, brand=brand, comment_conv=conv, inbound=inbound_msg, auto=auto
    )

    memory_before = (
        await db.execute(
            select(CustomerMemory).where(
                CustomerMemory.brand_id == brand_id,
                CustomerMemory.customer_key == conv.customer_key,
            )
        )
    ).scalar_one_or_none()

    from sqlalchemy import func

    approved_n = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand_id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )

    ai_result: dict[str, Any] | None = None
    process_target_id = injected["conversation_id"]
    skipped_ai_reason = None

    if injected.get("moderation") and injected["moderation"].get("hidden"):
        skipped_ai_reason = "Comment hidden by moderation — AI reply skipped"
        run_ai = False

    if comment_to_dm and comment_to_dm.get("matched") and comment_to_dm.get("dm_conversation_id"):
        # Product/answer path goes to simulated private DM, not public comment
        process_target_id = comment_to_dm["dm_conversation_id"]

    if run_ai:
        ai_result = await process_conversation(db, process_target_id, force=True)
    elif skipped_ai_reason:
        ai_result = {
            "status": "skipped_moderation",
            "outcome_kind": "moderation_skip",
            "reason": skipped_ai_reason,
            "delivery_intent": "none",
            "delivery_status": "poc_local",
            "delivery_label": "SIMULATED — comment hidden locally (Meta not called)",
            "simulated": True,
        }

    if ai_result is not None and "outcome_kind" not in ai_result:
        status_tmp = str(ai_result.get("status") or "")
        classification_tmp = str(ai_result.get("classification") or "")
        if classification_tmp == "rate_limited" or "rate limit" in str(ai_result.get("reason") or "").lower():
            ai_result["outcome_kind"] = "rate_limited"
        elif status_tmp == "replied":
            ai_result["outcome_kind"] = "ai_reply"
        elif status_tmp == "escalated":
            ai_result["outcome_kind"] = "escalated"
        elif status_tmp == "human_takeover":
            ai_result["outcome_kind"] = "human_takeover"
        else:
            ai_result["outcome_kind"] = status_tmp or "unknown"

    # Explicit price-knowledge check for product-price style enquiries
    if ai_result is not None:
        ai_result["knowledge_price_evidence"] = _price_knowledge_evidence(
            ai_result.get("knowledge_used") or [],
            ai_result.get("reply") or ai_result.get("generated_response"),
            body,
        )

    memory_after = (
        await db.execute(
            select(CustomerMemory).where(
                CustomerMemory.brand_id == brand_id,
                CustomerMemory.customer_key == conv.customer_key,
            )
        )
    ).scalar_one_or_none()

    # Load messages for the processed conversation
    processed_id = uuid.UUID(process_target_id)
    processed = (
        await db.execute(
            select(Conversation)
            .where(Conversation.id == processed_id)
            .options(selectinload(Conversation.messages))
        )
    ).scalar_one()
    msgs = sorted(processed.messages, key=lambda m: m.created_at or _now())

    status = (ai_result or {}).get("status") or "injected_only"
    intent = (ai_result or {}).get("delivery_intent")
    if not intent:
        if status in {
            "human_takeover",
            "automation_disabled",
            "global_shutdown",
            "brand_paused",
            "dms_disabled",
            "comments_disabled",
            "waiting_grouping",
            "missing",
            "injected_only",
            "skipped_moderation",
        }:
            intent = "none"
        else:
            intent = _delivery_intent(
                processed.channel,
                str(status),
                comment_to_dm=bool(comment_to_dm and comment_to_dm.get("matched")),
            )

    return {
        "simulated": True,
        "meta_called": False,
        "delivery_warning": "SIMULATED — nothing was sent to Meta/Instagram/Facebook",
        "brand": {"id": str(brand.id), "name": brand.name, "slug": brand.slug},
        "approved_knowledge_count": int(approved_n or 0),
        "inbound": injected["inbound_message"],
        "moderation": injected.get("moderation"),
        "comment_to_dm": comment_to_dm,
        "conversation_id": injected["conversation_id"],
        "processed_conversation_id": process_target_id,
        "channel": channel,
        "customer": {
            "key": conv.customer_key,
            "name": conv.customer_name,
            "username": conv.customer_username,
        },
        "memory_before": memory_before.summary if memory_before else None,
        "memory_after": memory_after.summary if memory_after else None,
        "ai": {
            **(ai_result or {}),
            "delivery_intent": intent,
            "generated_response": (ai_result or {}).get("reply")
            or (ai_result or {}).get("holding_message")
            or _latest_outbound_body(msgs),
            "knowledge_used": (ai_result or {}).get("knowledge_used") or [],
        },
        "decision_summary": _decision_summary(
            status=str(status),
            intent=intent,
            comment_to_dm=comment_to_dm,
            moderation=injected.get("moderation"),
            ai=ai_result,
        ),
        "messages": [
            {
                "id": str(m.id),
                "direction": m.direction.value,
                "sender": m.sender.value,
                "body": m.body,
                "classification": m.classification,
                "confidence": m.confidence,
                "hidden": m.is_hidden_comment,
                "meta": m.meta or {},
            }
            for m in msgs[-12:]
        ],
    }


def _latest_outbound_body(messages: list[Message]) -> str | None:
    for m in reversed(messages):
        if m.direction == MessageDirection.outbound:
            return m.body
    return None


def _price_knowledge_evidence(
    knowledge_used: list[dict[str, Any]],
    reply: str | None,
    inbound_body: str,
) -> dict[str, Any]:
    """Whether approved knowledge likely grounded a price answer (no invention check)."""
    blob = " ".join(
        f"{k.get('title') or ''} {k.get('excerpt') or ''}" for k in knowledge_used
    ).lower()
    reply_l = (reply or "").lower()
    inbound_l = inbound_body.lower()
    mentions_hyaluronic = "hyaluronic" in inbound_l
    knowledge_has_product = any(
        "hyaluronic" in (k.get("title") or "").lower()
        or "hyaluronic" in (k.get("excerpt") or "").lower()
        for k in knowledge_used
    )
    price_in_knowledge = bool(re.search(r"rs\.?\s*3[, ]?250|3250", blob))
    price_in_reply = bool(re.search(r"rs\.?\s*3[, ]?250|3250", reply_l))
    return {
        "checked": mentions_hyaluronic or "price" in inbound_l,
        "knowledge_included_product": knowledge_has_product,
        "price_found_in_approved_knowledge": price_in_knowledge,
        "price_stated_in_reply": price_in_reply,
        "grounded": bool(price_in_knowledge and price_in_reply),
    }


def _decision_summary(
    *,
    status: str,
    intent: str,
    comment_to_dm: dict[str, Any] | None,
    moderation: dict[str, Any] | None,
    ai: dict[str, Any] | None,
) -> str:
    parts: list[str] = []
    if moderation and moderation.get("hidden"):
        parts.append("Moderation hid the public comment locally (simulated).")
    if comment_to_dm and comment_to_dm.get("matched"):
        parts.append(
            f"Keyword comment-to-DM matched ({', '.join(comment_to_dm.get('matched_keywords') or [])}) "
            "→ answer routed to simulated private DM."
        )
    if status == "escalated":
        parts.append(
            f"AI escalated to human; holding message stored locally. Reason: {(ai or {}).get('reason')}"
        )
    elif status == "replied":
        if intent == "private_dm":
            parts.append("AI would send a private DM (stored locally — Meta not connected).")
        elif intent == "public_comment":
            parts.append("AI would reply publicly on the comment (stored locally — Meta not connected).")
        else:
            parts.append("AI replied (simulated local delivery).")
    elif status == "human_takeover":
        parts.append("Skipped — human takeover / automation paused.")
    elif status == "skipped_moderation":
        parts.append("AI skipped because comment was hidden.")
    elif status == "injected_only":
        parts.append("Inbound injected only (AI not run).")
    else:
        parts.append(f"Pipeline status: {status}")
    parts.append("Meta was NOT called.")
    return " ".join(parts)


async def run_preset_suite(
    db: AsyncSession,
    *,
    brand_id: uuid.UUID,
    scenario_ids: list[str] | None = None,
    pace_seconds: float = 2.5,
) -> dict[str, Any]:
    import asyncio

    from app.services.ai.usage import usage_tracker

    selected = PRESET_SCENARIOS
    if scenario_ids:
        wanted = set(scenario_ids)
        selected = [s for s in PRESET_SCENARIOS if s["id"] in wanted]
    results = []
    for i, spec in enumerate(selected):
        # Pace Groq free-tier calls between scenarios
        if i > 0 and pace_seconds > 0:
            snap = usage_tracker.snapshot()
            wait = pace_seconds
            if snap.rate_limited:
                wait = max(wait, 12.0)
            await asyncio.sleep(wait)
        # Unique customer key per suite run so threads don't collide oddly
        key = f"suite_{spec['id']}_{uuid.uuid4().hex[:6]}"
        try:
            turn = await run_simulated_turn(
                db,
                brand_id=brand_id,
                channel=spec["channel"],
                body=spec["body"],
                customer_name=spec.get("customer_name"),
                customer_username=spec.get("customer_username"),
                customer_key=key,
                prior_messages=spec.get("prior_messages"),
                run_ai=True,
            )
            ai_status = ((turn.get("ai") or {}).get("status"))
            classification = ((turn.get("ai") or {}).get("classification"))
            results.append(
                {
                    "scenario_id": spec["id"],
                    "label": spec["label"],
                    "expect": spec["expect"],
                    "ok": True,
                    "rate_limited": classification == "rate_limited",
                    "ai_status": ai_status,
                    "result": turn,
                }
            )
        except Exception as exc:  # noqa: BLE001
            results.append(
                {
                    "scenario_id": spec["id"],
                    "label": spec["label"],
                    "expect": spec["expect"],
                    "ok": False,
                    "error": str(exc),
                }
            )
    return {
        "simulated": True,
        "meta_called": False,
        "brand_id": str(brand_id),
        "total": len(results),
        "passed": sum(1 for r in results if r.get("ok")),
        "failed": sum(1 for r in results if not r.get("ok")),
        "rate_limited_count": sum(1 for r in results if r.get("rate_limited")),
        "results": results,
    }
