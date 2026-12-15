"""Seed and remove fictional demo brands — fully separate from real client data."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AIPersonality,
    AccountConnectionStatus,
    ActivityCategory,
    Brand,
    BrandAutomationSettings,
    BrandStatus,
    Conversation,
    CustomerMemory,
    Escalation,
    EscalationStatus,
    KnowledgeApproval,
    KnowledgeItem,
    KnowledgeType,
    Message,
    MessageChannel,
    MessageDirection,
    MessageSender,
    SocialAccount,
    SocialPlatform,
)
from app.services.activity import log_activity

DEMO_SLUGS = (
    "demo-harbor-roast",
    "demo-northline-fitness",
    "demo-lumen-skin",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def demo_brand_count(db: AsyncSession) -> int:
    return (
        await db.scalar(select(func.count()).select_from(Brand).where(Brand.is_demo.is_(True)))
        or 0
    )


async def list_demo_brands(db: AsyncSession) -> list[Brand]:
    result = await db.execute(
        select(Brand).where(Brand.is_demo.is_(True)).order_by(Brand.name)
    )
    return list(result.scalars().all())


async def ensure_demo_data(db: AsyncSession) -> dict[str, Any]:
    """Idempotent seed: creates demo brands only if none exist."""
    existing = await demo_brand_count(db)
    if existing > 0:
        return {"seeded": False, "demo_brands": existing, "message": "Demo data already present"}

    brands = await _seed_all(db)
    await log_activity(
        db,
        action="demo_data_seeded",
        message=f"Seeded {len(brands)} fictional demo brands for local testing",
        category=ActivityCategory.system,
        meta={"slugs": list(DEMO_SLUGS)},
    )
    return {
        "seeded": True,
        "demo_brands": len(brands),
        "message": "Demo brands created",
        "brands": [{"id": str(b.id), "name": b.name, "slug": b.slug} for b in brands],
    }


async def remove_all_demo_data(db: AsyncSession, admin_id) -> dict[str, Any]:
    """Delete every brand with is_demo=True. Cascades related rows. Never touches real brands."""
    brands = await list_demo_brands(db)
    count = len(brands)
    names = [b.name for b in brands]
    if count:
        await db.execute(delete(Brand).where(Brand.is_demo.is_(True)))
        await db.flush()
    await log_activity(
        db,
        action="demo_data_removed",
        message=f"Removed {count} demo brand(s): {', '.join(names) if names else 'none'}",
        category=ActivityCategory.settings,
        admin_id=admin_id,
        meta={"removed": names},
    )
    return {"removed": count, "names": names}


async def reseed_demo_data(db: AsyncSession, admin_id) -> dict[str, Any]:
    removed = await remove_all_demo_data(db, admin_id)
    seeded = await ensure_demo_data(db)
    return {"removed": removed, "seeded": seeded}


async def _seed_all(db: AsyncSession) -> list[Brand]:
    specs = [
        {
            "name": "[DEMO] Harbor Roast Coffee",
            "slug": "demo-harbor-roast",
            "description": "Fictional specialty coffee roaster — demo only.",
            "website_url": "https://example.com/demo/harbor-roast",
            "tone": "warm and knowledgeable",
            "personality_name": "Harbor Barista Bot",
            "holding": "Thanks for reaching out to Harbor Roast — a teammate will follow up shortly.",
            "knowledge": [
                (
                    "Shipping policy",
                    "We ship roasted-to-order beans within 48 hours. Free shipping over $45 in the US.",
                    KnowledgeType.policy,
                ),
                (
                    "Subscription FAQ",
                    "Subscriptions can pause anytime from the account portal. Billing is monthly on the signup date.",
                    KnowledgeType.faq,
                ),
                (
                    "Best seller",
                    "Harbor Blend is our best seller — medium roast, notes of chocolate and citrus.",
                    KnowledgeType.product,
                ),
            ],
            "conversations": [
                {
                    "channel": MessageChannel.ig_dm,
                    "platform": SocialPlatform.instagram,
                    "customer_key": "demo_ig_maya",
                    "customer_name": "Maya Chen",
                    "customer_username": "maya.roasts",
                    "unread": True,
                    "unanswered": True,
                    "messages": [
                        ("inbound", "customer", "Do you ship to Canada?"),
                    ],
                },
                {
                    "channel": MessageChannel.fb_messenger,
                    "platform": SocialPlatform.facebook,
                    "customer_key": "demo_fb_jordan",
                    "customer_name": "Jordan Lee",
                    "customer_username": None,
                    "unread": False,
                    "unanswered": False,
                    "messages": [
                        ("inbound", "customer", "What's your best seller?"),
                        (
                            "outbound",
                            "ai",
                            "Our best seller is Harbor Blend — medium roast with chocolate and citrus notes. Happy to recommend a grind size if you tell me your brew method!",
                        ),
                    ],
                },
                {
                    "channel": MessageChannel.ig_comment,
                    "platform": SocialPlatform.instagram,
                    "customer_key": "demo_ig_sam",
                    "customer_name": "Sam Ortiz",
                    "customer_username": "sam.pours",
                    "unread": True,
                    "unanswered": True,
                    "messages": [
                        ("inbound", "customer", "Price for a 12oz bag of Harbor Blend?"),
                    ],
                    "escalate": True,
                    "escalate_reason": "Demo: price not in approved knowledge — holding for human",
                },
            ],
        },
        {
            "name": "[DEMO] Northline Fitness",
            "slug": "demo-northline-fitness",
            "description": "Fictional boutique gym — demo only.",
            "website_url": "https://example.com/demo/northline",
            "tone": "motivating and clear",
            "personality_name": "Northline Coach",
            "holding": "Thanks for messaging Northline Fitness — a coach will reply soon.",
            "knowledge": [
                (
                    "Membership tiers",
                    "Starter $49/mo (gym floor). Plus $79/mo (classes included). Unlimited $99/mo (PT intro + classes).",
                    KnowledgeType.product,
                ),
                (
                    "Hours",
                    "Open 5am–10pm weekdays, 7am–8pm weekends. Holiday hours posted on the Facebook Page.",
                    KnowledgeType.faq,
                ),
                (
                    "Cancel policy",
                    "Cancel anytime with 7 days notice before the next billing cycle. No cancellation fee.",
                    KnowledgeType.policy,
                ),
            ],
            "conversations": [
                {
                    "channel": MessageChannel.fb_messenger,
                    "platform": SocialPlatform.facebook,
                    "customer_key": "demo_fb_alex",
                    "customer_name": "Alex Rivera",
                    "customer_username": None,
                    "unread": True,
                    "unanswered": True,
                    "messages": [
                        ("inbound", "customer", "How much is the Plus membership?"),
                    ],
                },
                {
                    "channel": MessageChannel.ig_dm,
                    "platform": SocialPlatform.instagram,
                    "customer_key": "demo_ig_priya",
                    "customer_name": "Priya Nair",
                    "customer_username": "priya.moves",
                    "unread": False,
                    "unanswered": False,
                    "human_takeover": True,
                    "messages": [
                        ("inbound", "customer", "Can I pause my membership for travel?"),
                        (
                            "outbound",
                            "human",
                            "Yes — we can pause for up to 30 days. Reply with your member email and travel dates and I'll set it up.",
                        ),
                    ],
                },
                {
                    "channel": MessageChannel.fb_comment,
                    "platform": SocialPlatform.facebook,
                    "customer_key": "demo_fb_spam",
                    "customer_name": "Promo Bot",
                    "customer_username": None,
                    "unread": False,
                    "unanswered": False,
                    "messages": [
                        ("inbound", "customer", "Buy followers cheap!!! crypto giveaway"),
                    ],
                    "hidden": True,
                },
            ],
        },
        {
            "name": "[DEMO] Lumen Skin Co",
            "slug": "demo-lumen-skin",
            "description": "Fictional clean skincare brand — demo only.",
            "website_url": "https://example.com/demo/lumen-skin",
            "tone": "calm and clinical-friendly",
            "personality_name": "Lumen Care Guide",
            "holding": "Thanks for contacting Lumen Skin — a specialist will follow up shortly.",
            "knowledge": [
                (
                    "Return policy",
                    "Unopened products may be returned within 30 days with receipt. Opened products are final sale for hygiene reasons.",
                    KnowledgeType.policy,
                ),
                (
                    "Glow Serum",
                    "Glow Serum is fragrance-free, suitable for sensitive skin. Use 2–3 drops after cleansing, morning and night.",
                    KnowledgeType.product,
                ),
                (
                    "Ingredients FAQ",
                    "We do not use parabens or sulfates. Full INCI lists are on each product page.",
                    KnowledgeType.faq,
                ),
            ],
            "conversations": [
                {
                    "channel": MessageChannel.ig_dm,
                    "platform": SocialPlatform.instagram,
                    "customer_key": "demo_ig_elena",
                    "customer_name": "Elena Brooks",
                    "customer_username": "elena.skin",
                    "unread": True,
                    "unanswered": True,
                    "messages": [
                        ("inbound", "customer", "Is Glow Serum okay for sensitive skin?"),
                        ("inbound", "customer", "Also — can I return if it doesn't work?"),
                    ],
                },
                {
                    "channel": MessageChannel.fb_messenger,
                    "platform": SocialPlatform.facebook,
                    "customer_key": "demo_fb_chris",
                    "customer_name": "Chris Patel",
                    "customer_username": None,
                    "unread": False,
                    "unanswered": False,
                    "messages": [
                        ("inbound", "customer", "Do you use parabens?"),
                        (
                            "outbound",
                            "ai",
                            "We don't use parabens or sulfates. You'll find the full ingredient list on each product page — happy to look up a specific item if you share the name!",
                        ),
                    ],
                },
            ],
        },
    ]

    created: list[Brand] = []
    for spec in specs:
        brand = await _create_demo_brand(db, spec)
        created.append(brand)
    return created


async def _create_demo_brand(db: AsyncSession, spec: dict[str, Any]) -> Brand:
    brand = Brand(
        name=spec["name"],
        slug=spec["slug"],
        status=BrandStatus.active,
        description=spec["description"],
        website_url=spec["website_url"],
        timezone="America/New_York",
        setup_complete=True,
        is_demo=True,
        settings={"demo": True, "label": "DEMO"},
    )
    db.add(brand)
    await db.flush()

    db.add(
        AIPersonality(
            brand_id=brand.id,
            display_name=spec["personality_name"],
            tone=spec["tone"],
            voice_guidelines="Demo personality. Use only approved knowledge. Never invent prices or policies.",
            do_list="Be helpful, concise, on-brand.",
            dont_list="Don't invent medical advice, discounts, or inventory claims.",
            language="en",
        )
    )
    db.add(
        BrandAutomationSettings(
            brand_id=brand.id,
            automation_enabled=True,
            reply_to_dms=True,
            reply_to_comments=True,
            moderate_comments=True,
            keyword_comment_to_dm=True,
            comment_keywords=["price", "membership", "shipping"],
            spam_keywords=["buy followers", "crypto giveaway"],
            holding_message=spec["holding"],
            grouping_window_seconds=15,
        )
    )

    # Fake connected accounts (no real tokens) so UI shows connection state for demos
    fb = SocialAccount(
        brand_id=brand.id,
        platform=SocialPlatform.facebook,
        external_id=f"demo_page_{spec['slug']}",
        name=f"{spec['name']} Page",
        page_id=f"demo_page_{spec['slug']}",
        status=AccountConnectionStatus.connected,
        access_token_encrypted=None,
        meta={"demo": True},
        last_error=None,
    )
    ig = SocialAccount(
        brand_id=brand.id,
        platform=SocialPlatform.instagram,
        external_id=f"demo_ig_{spec['slug']}",
        name=f"{spec['name']} IG",
        username=spec["slug"].replace("demo-", ""),
        page_id=f"demo_page_{spec['slug']}",
        ig_business_id=f"demo_ig_{spec['slug']}",
        status=AccountConnectionStatus.connected,
        access_token_encrypted=None,
        meta={"demo": True},
    )
    db.add(fb)
    db.add(ig)

    for title, content, ktype in spec["knowledge"]:
        db.add(
            KnowledgeItem(
                brand_id=brand.id,
                title=title,
                content=content,
                knowledge_type=ktype,
                approval_status=KnowledgeApproval.approved,
                tags=["demo"],
            )
        )

    base_time = _now() - timedelta(hours=6)
    for i, conv_spec in enumerate(spec["conversations"]):
        thread_id = f"{conv_spec['customer_key']}_{i}"
        conv = Conversation(
            brand_id=brand.id,
            platform=conv_spec["platform"],
            channel=conv_spec["channel"],
            external_thread_id=thread_id,
            customer_key=conv_spec["customer_key"],
            customer_name=conv_spec.get("customer_name"),
            customer_username=conv_spec.get("customer_username"),
            is_unread=conv_spec.get("unread", True),
            is_unanswered=conv_spec.get("unanswered", True),
            human_takeover=conv_spec.get("human_takeover", False),
            automation_paused=conv_spec.get("human_takeover", False),
            last_message_at=base_time + timedelta(minutes=i * 12),
            last_customer_message_at=base_time + timedelta(minutes=i * 12),
            meta={"demo": True},
        )
        db.add(conv)
        await db.flush()

        for j, (direction, sender, body) in enumerate(conv_spec["messages"]):
            msg = Message(
                brand_id=brand.id,
                conversation_id=conv.id,
                external_id=f"demo_msg_{thread_id}_{j}",
                direction=MessageDirection(direction),
                sender=MessageSender(sender),
                channel=conv_spec["channel"],
                body=body,
                is_hidden_comment=bool(conv_spec.get("hidden") and direction == "inbound"),
                classification="spam_hidden" if conv_spec.get("hidden") else None,
                confidence=0.9 if sender == "ai" else None,
                meta={"demo": True},
                created_at=base_time + timedelta(minutes=i * 12 + j),
            )
            db.add(msg)

        db.add(
            CustomerMemory(
                brand_id=brand.id,
                customer_key=conv_spec["customer_key"],
                summary=f"Demo customer {conv_spec.get('customer_name') or conv_spec['customer_key']}",
                facts=["demo_seed"],
                last_interaction_at=base_time + timedelta(minutes=i * 12),
            )
        )

        if conv_spec.get("escalate"):
            db.add(
                Escalation(
                    brand_id=brand.id,
                    conversation_id=conv.id,
                    status=EscalationStatus.open,
                    reason=conv_spec.get("escalate_reason") or "Demo escalation",
                    priority="normal",
                    email_notified=True,
                    meta={"demo": True},
                )
            )

    await db.flush()
    return brand
