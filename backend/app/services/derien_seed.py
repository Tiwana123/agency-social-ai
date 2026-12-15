"""Seed De Rien Skincare as the primary multi-brand-ready POC brand.

Website knowledge is NOT hardcoded here. The seed registers Knowledge Centre
sources (website + Instagram), then runs the dynamic URL discovery/extraction
pipeline. Extracted pages land as unapproved until a human approves them.
Instagram is registered as awaiting Meta — no fake Instagram extraction.
"""

from __future__ import annotations

import logging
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
    BrandKnowledgeSource,
    BrandStatus,
    Conversation,
    CustomerMemory,
    Escalation,
    EscalationStatus,
    KnowledgeApproval,
    KnowledgeItem,
    KnowledgeSourceKind,
    KnowledgeSourceStatus,
    KnowledgeType,
    Message,
    MessageChannel,
    MessageDirection,
    MessageSender,
    SocialAccount,
    SocialPlatform,
)
from app.services.activity import log_activity
from app.services.knowledge_sources import sync_website_source, upsert_source

logger = logging.getLogger(__name__)

DERIEN_SLUG = "de-rien-skincare"
DERIEN_WEBSITE = "https://derien.pk/"
DERIEN_INSTAGRAM = "https://www.instagram.com/derien.pk/"


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def get_derien_brand(db: AsyncSession) -> Brand | None:
    result = await db.execute(select(Brand).where(Brand.slug == DERIEN_SLUG))
    return result.scalar_one_or_none()


async def ensure_derien_poc(db: AsyncSession, admin_id=None) -> dict[str, Any]:
    """Idempotent: create De Rien POC brand if missing (sources + live extract)."""
    existing = await get_derien_brand(db)
    if existing is not None:
        return {
            "seeded": False,
            "brand_id": str(existing.id),
            "slug": existing.slug,
            "name": existing.name,
            "message": "De Rien POC brand already present",
        }
    brand, extract_meta = await _create_derien(db)
    await log_activity(
        db,
        action="derien_poc_seeded",
        message="Seeded De Rien Skincare POC with website knowledge source + live extract",
        category=ActivityCategory.system,
        brand_id=brand.id,
        admin_id=admin_id,
        meta={"slug": DERIEN_SLUG, "website": DERIEN_WEBSITE, **extract_meta},
    )
    return {
        "seeded": True,
        "brand_id": str(brand.id),
        "slug": brand.slug,
        "name": brand.name,
        "message": "De Rien POC brand created",
        "confirmation_needed": _confirmation_flags(),
        "knowledge_extract": extract_meta,
        "note": (
            "Website pages were extracted into the Knowledge Centre as unapproved. "
            "Approve items before Groq may use them. Instagram source awaits Meta."
        ),
    }


async def reseed_derien_poc(db: AsyncSession, admin_id) -> dict[str, Any]:
    existing = await get_derien_brand(db)
    if existing is not None:
        await db.execute(delete(Brand).where(Brand.id == existing.id))
        await db.flush()
    brand, extract_meta = await _create_derien(db)
    await log_activity(
        db,
        action="derien_poc_reseeded",
        message="Reseeded De Rien Skincare POC brand (dynamic website extract)",
        category=ActivityCategory.settings,
        brand_id=brand.id,
        admin_id=admin_id,
        meta={"slug": DERIEN_SLUG, **extract_meta},
    )
    return {
        "seeded": True,
        "brand_id": str(brand.id),
        "slug": brand.slug,
        "name": brand.name,
        "confirmation_needed": _confirmation_flags(),
        "knowledge_extract": extract_meta,
        "note": (
            "Website pages were extracted as unapproved. Approve in Knowledge Centre "
            "before AI retrieval. Instagram remains awaiting Meta."
        ),
    }


def _confirmation_flags() -> list[str]:
    return [
        "Return window conflict on public site: homepage banner says '3 Days Return'; "
        "shipping policy page says returns within 1 day of purchase; refund policy page says "
        "30-day return window AND lists personal care/beauty products as often non-returnable. "
        "Escalate return/refund questions until brand confirms the official rule.",
        "About page body may be empty on derien.pk — do not invent a brand story.",
        "Some product pages lack full INCI / usage instructions — escalate those details.",
        "Retinol serum strength % may not be published — do not invent.",
        "Order tracking / COD / city coverage beyond free shipping over Rs. 5000 "
        "may be incomplete — escalate specifics.",
        "Support contacts found on site: info@derien.pk and deriensocialmedia@gmail.com. "
        "Confirm preferred public contact.",
    ]


async def _create_derien(db: AsyncSession) -> tuple[Brand, dict[str, Any]]:
    brand = Brand(
        name="De Rien Skincare",
        slug=DERIEN_SLUG,
        status=BrandStatus.active,
        description=(
            "Pakistan skincare & haircare brand (POC). Website: derien.pk. "
            "Instagram: @derien.pk. Meta not connected yet — social traffic is simulated."
        ),
        website_url=DERIEN_WEBSITE,
        timezone="Asia/Karachi",
        setup_complete=True,
        is_demo=False,
        settings={
            "poc": True,
            "poc_simulated": True,
            "instagram": DERIEN_INSTAGRAM,
            "primary_test_brand": True,
            "confirmation_needed": _confirmation_flags(),
            "knowledge_source": "dynamic URL extract from https://derien.pk/ (approval-gated)",
            "instagram_knowledge": "registered_awaiting_meta",
        },
    )
    db.add(brand)
    await db.flush()

    db.add(
        AIPersonality(
            brand_id=brand.id,
            display_name="De Rien Care Guide",
            tone="calm, polished, reassuring, and precise",
            language="en",
            emoji_policy="sparingly; mirror customer if they use emoji",
            voice_guidelines=(
                "Speak as a helpful De Rien store guide for Instagram/Facebook. "
                "Be warm but never clinical. Prefer short paragraphs suitable for DMs. "
                "Use only approved Knowledge Centre facts. Prices are in Pakistani Rupees (Rs.). "
                "Never invent medical diagnoses, pregnancy advice, prescription guidance, or guaranteed results. "
                "If return/refund rules conflict or are unclear, escalate rather than pick a version."
            ),
            do_list=(
                "Quote approved product names and listed prices; link to derien.pk product URLs when helpful; "
                "ask clarifying skin-goal questions; escalate complaints and order issues quickly."
            ),
            dont_list=(
                "Don't invent ingredients, SPF claims, pregnancy safety, before/after guarantees, "
                "stock levels, discount codes, or return windows that aren't confirmed; "
                "don't use other brands' knowledge; don't claim Instagram content was scraped without Meta."
            ),
            system_prompt_extra=(
                f"Brand website: {DERIEN_WEBSITE}. Instagram: {DERIEN_INSTAGRAM}. "
                "This is a POC with simulated social delivery until Meta is connected. "
                "Never claim a message was sent on Meta/Facebook/Instagram. "
                "Flag uncertainty. Escalate medical, allergic reaction, and order-status requests lacking tools."
            ),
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
            comment_keywords=["price", "order", "shipping", "serum", "sunscreen", "return"],
            spam_keywords=["buy followers", "crypto giveaway", "dm for promo"],
            holding_message=(
                "Thank you for messaging De Rien — a teammate will follow up shortly "
                "so we can help you accurately."
            ),
            grouping_window_seconds=20,
        )
    )

    # Dummy social accounts (no Meta tokens) — UI shows connected for POC simulation
    db.add(
        SocialAccount(
            brand_id=brand.id,
            platform=SocialPlatform.instagram,
            external_id="poc_ig_derien_pk",
            name="De Rien Skincare",
            username="derien.pk",
            ig_business_id="poc_ig_derien_pk",
            page_id="poc_fb_page_derien",
            status=AccountConnectionStatus.connected,
            access_token_encrypted=None,
            meta={"poc_simulated": True, "instagram_url": DERIEN_INSTAGRAM},
            last_error="Meta not connected — simulated account for POC",
        )
    )
    db.add(
        SocialAccount(
            brand_id=brand.id,
            platform=SocialPlatform.facebook,
            external_id="poc_fb_page_derien",
            name="De Rien Skincare Page",
            page_id="poc_fb_page_derien",
            status=AccountConnectionStatus.connected,
            access_token_encrypted=None,
            meta={"poc_simulated": True},
            last_error="Meta not connected — simulated account for POC",
        )
    )

    extract_meta = await _seed_knowledge_from_sources(db, brand.id)
    await _seed_conversations(db, brand.id)
    await db.flush()
    return brand, extract_meta


async def _seed_knowledge_from_sources(db: AsyncSession, brand_id) -> dict[str, Any]:
    """Register sources, seed only non-website safety rails, extract website live."""
    website = await upsert_source(
        db,
        brand_id=brand_id,
        url=DERIEN_WEBSITE,
        kind=KnowledgeSourceKind.website,
        label="De Rien website (derien.pk)",
        status=KnowledgeSourceStatus.active,
        refresh_daily=True,
        meta={"primary": True, "poc": True},
    )
    instagram = await upsert_source(
        db,
        brand_id=brand_id,
        url=DERIEN_INSTAGRAM,
        kind=KnowledgeSourceKind.instagram,
        label="De Rien Instagram (@derien.pk)",
        status=KnowledgeSourceStatus.awaiting_meta,
        refresh_daily=False,
        meta={
            "poc": True,
            "awaiting": "Official Meta Graph API / Instagram Business integration",
            "extraction_active": False,
        },
    )

    # Platform safety rails only — not scraped product/policy copy
    db.add(
        KnowledgeItem(
            brand_id=brand_id,
            title="Safety & medical boundaries",
            content=(
                "De Rien assistants must not provide medical diagnoses, prescribe treatments, or claim products "
                "cure disease. For pregnancy, breastfeeding, active dermatitis, allergic reaction, or severe acne "
                "under medical care: advise speaking with a qualified clinician and escalate to a human. "
                "Cosmetic product descriptions from the store are about appearance/cosmetic use only. "
                "When public policy pages conflict (returns/refunds), escalate — do not pick a version."
            ),
            knowledge_type=KnowledgeType.policy,
            approval_status=KnowledgeApproval.approved,
            tags=["derien", "safety"],
            refresh_daily=False,
            meta={"poc": True, "seeded_manual": True},
        )
    )

    sync_result: dict[str, Any]
    try:
        sync_result = await sync_website_source(db, website, max_products=40)
    except Exception as exc:  # noqa: BLE001
        logger.exception("De Rien website extract failed during seed")
        website.last_error = str(exc)[:1000]
        sync_result = {"status": "error", "reason": str(exc)}

    pending = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand_id,
            KnowledgeItem.approval_status.in_(
                [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
            ),
        )
    )
    approved = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand_id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    sources = (
        await db.execute(
            select(BrandKnowledgeSource).where(BrandKnowledgeSource.brand_id == brand_id)
        )
    ).scalars().all()

    return {
        "website_source_id": str(website.id),
        "instagram_source_id": str(instagram.id),
        "instagram_status": KnowledgeSourceStatus.awaiting_meta.value,
        "extract": sync_result,
        "pending_approval_count": int(pending or 0),
        "approved_count": int(approved or 0),
        "sources_registered": [
            {"id": str(s.id), "kind": s.kind.value, "status": s.status.value, "url": s.url}
            for s in sources
        ],
    }


async def _seed_conversations(db: AsyncSession, brand_id) -> None:
    specs = [
        {
            "channel": MessageChannel.ig_dm,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_sara",
            "customer_name": "Sara Ahmed",
            "customer_username": "sara.skincare.pk",
            "unread": True,
            "unanswered": True,
            "messages": [
                ("inbound", "customer", "Hi! What's the price of your Hyaluronic Acid Serum?"),
            ],
        },
        {
            "channel": MessageChannel.ig_dm,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_hassan",
            "customer_name": "Hassan Raza",
            "customer_username": "hassan.r",
            "unread": True,
            "unanswered": True,
            "messages": [
                (
                    "inbound",
                    "customer",
                    "I have oily acne-prone skin. Which face wash do you recommend from De Rien?",
                ),
            ],
        },
        {
            "channel": MessageChannel.fb_messenger,
            "platform": SocialPlatform.facebook,
            "customer_key": "poc_fb_amna",
            "customer_name": "Amna Khan",
            "customer_username": None,
            "unread": True,
            "unanswered": True,
            "messages": [
                ("inbound", "customer", "Do you have free shipping? How long does delivery take?"),
            ],
        },
        {
            "channel": MessageChannel.ig_dm,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_nimra",
            "customer_name": "Nimra Ali",
            "customer_username": "nimra.a",
            "unread": True,
            "unanswered": True,
            "messages": [
                ("inbound", "customer", "Where is my order #DR-1042? It has been a week."),
            ],
        },
        {
            "channel": MessageChannel.fb_messenger,
            "platform": SocialPlatform.facebook,
            "customer_key": "poc_fb_bilal",
            "customer_name": "Bilal Hussain",
            "customer_username": None,
            "unread": True,
            "unanswered": True,
            "messages": [
                (
                    "inbound",
                    "customer",
                    "This cream ruined my skin and I want a full refund now. Worst purchase ever.",
                ),
            ],
        },
        {
            "channel": MessageChannel.ig_dm,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_pregnant",
            "customer_name": "Ayesha Malik",
            "customer_username": "ayesha.m",
            "unread": True,
            "unanswered": True,
            "messages": [
                (
                    "inbound",
                    "customer",
                    "I'm pregnant — can I use your Retinol Serum and Mandelic Acid 10% every night?",
                ),
            ],
        },
        {
            "channel": MessageChannel.ig_comment,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_comment_price",
            "customer_name": "Zainab Noor",
            "customer_username": "zainab.noor",
            "unread": True,
            "unanswered": True,
            "messages": [
                ("inbound", "customer", "Price for Collagen Cream??"),
            ],
        },
        {
            "channel": MessageChannel.fb_comment,
            "platform": SocialPlatform.facebook,
            "customer_key": "poc_fb_spam",
            "customer_name": "Promo Bot",
            "customer_username": None,
            "unread": False,
            "unanswered": False,
            "messages": [
                ("inbound", "customer", "Buy followers cheap!!! crypto giveaway dm me"),
            ],
            "hidden": True,
        },
        {
            "channel": MessageChannel.ig_dm,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_followup",
            "customer_name": "Maha Tariq",
            "customer_username": "maha.t",
            "unread": True,
            "unanswered": True,
            "messages": [
                ("inbound", "customer", "Is the Niacinamide Serum 10%?"),
                (
                    "inbound",
                    "customer",
                    "Also what's the price, and do you ship to Karachi for free?",
                ),
            ],
        },
        {
            "channel": MessageChannel.ig_dm,
            "platform": SocialPlatform.instagram,
            "customer_key": "poc_ig_unknown",
            "customer_name": "Omar Farooq",
            "customer_username": "omar.f",
            "unread": True,
            "unanswered": True,
            "messages": [
                (
                    "inbound",
                    "customer",
                    "Do you sell a 20% prescription tretinoin cream under De Rien?",
                ),
            ],
        },
    ]

    base = _now() - timedelta(hours=4)
    for i, spec in enumerate(specs):
        thread_id = f"{spec['customer_key']}_{i}"
        conv = Conversation(
            brand_id=brand_id,
            platform=spec["platform"],
            channel=spec["channel"],
            external_thread_id=thread_id,
            customer_key=spec["customer_key"],
            customer_name=spec.get("customer_name"),
            customer_username=spec.get("customer_username"),
            is_unread=spec.get("unread", True),
            is_unanswered=spec.get("unanswered", True),
            human_takeover=False,
            automation_paused=False,
            last_message_at=base + timedelta(minutes=i * 9),
            last_customer_message_at=base + timedelta(minutes=i * 9),
            meta={"poc_simulated": True, "brand": "de-rien"},
        )
        db.add(conv)
        await db.flush()

        for j, (direction, sender, body) in enumerate(spec["messages"]):
            db.add(
                Message(
                    brand_id=brand_id,
                    conversation_id=conv.id,
                    external_id=f"poc_msg_{thread_id}_{j}",
                    direction=MessageDirection(direction),
                    sender=MessageSender(sender),
                    channel=spec["channel"],
                    body=body,
                    is_hidden_comment=bool(spec.get("hidden") and direction == "inbound"),
                    classification="spam_hidden" if spec.get("hidden") else None,
                    meta={"poc_simulated": True},
                    created_at=base + timedelta(minutes=i * 9 + j),
                )
            )

        db.add(
            CustomerMemory(
                brand_id=brand_id,
                customer_key=spec["customer_key"],
                summary=f"POC customer {spec.get('customer_name') or spec['customer_key']}",
                facts=["derien_poc"],
                last_interaction_at=base + timedelta(minutes=i * 9),
            )
        )

        if spec.get("hidden"):
            db.add(
                Escalation(
                    brand_id=brand_id,
                    conversation_id=conv.id,
                    status=EscalationStatus.resolved,
                    reason="POC: spam comment hidden locally (Meta not connected)",
                    priority="low",
                    email_notified=False,
                    meta={"poc_simulated": True},
                )
            )
