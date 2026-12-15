"""Seed De Rien Skincare as the primary multi-brand-ready POC brand.

Knowledge is sourced from https://derien.pk/ (Shopify product JSON + published policies).
Conflicting or incomplete public info is stored with conflict flags — the AI must escalate,
never invent.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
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

DERIEN_SLUG = "de-rien-skincare"
DERIEN_WEBSITE = "https://derien.pk/"
DERIEN_INSTAGRAM = "https://www.instagram.com/derien.pk/"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pkr(amount: float) -> str:
    # Prices scraped from Shopify variant.price (PKR)
    if amount == int(amount):
        return f"Rs. {int(amount):,}"
    return f"Rs. {amount:,.2f}"


# Product catalogue extracted from derien.pk product JSON (public storefront).
# Descriptions truncated/cleaned from product pages — no invented claims.
DERIEN_PRODUCTS: list[dict[str, Any]] = [
    {
        "title": "Sunscreen Cream SPF 60",
        "price": 1450,
        "url": "https://derien.pk/products/sunscreen-cream-spf-60",
        "details": "Brand: De Rien. Quantity: 40g. Skin type: for all skin types.",
    },
    {
        "title": "Tinted Sunscreen SPF 60+++",
        "price": 2450,
        "url": "https://derien.pk/products/best-tinted-sunscreen-spf-60",
        "details": "Store listing tagline: Flawless Coverage. Superior Protection. Confirm shade/usage guidance with brand before advising.",
    },
    {
        "title": "Sebum Control Gel SPF 50",
        "price": 1495,
        "url": "https://derien.pk/products/sebum-control-gel-spf-50",
        "details": "Listed ingredients include Avobenzone, Oxybenzone, Vitamin E, Glycerin, and other base ingredients (from product page).",
    },
    {
        "title": "Sunscreen Lotion with Glutathione",
        "price": 2350,
        "url": "https://derien.pk/products/sunscreen-lotion-with-glutathione",
        "details": "Store listing: Broad Spectrum Protection with Skin Brightening Effects.",
    },
    {
        "title": "Mandelic Acid 2% Facewash",
        "price": 1495,
        "url": "https://derien.pk/products/mandelic-acid-2-face-wash",
        "details": (
            "Product page: Gently exfoliate as you cleanse — 2% Mandelic Acid with antioxidant Vitamin E. "
            "Described as a non-stripping daily face wash for oily and acne-prone skin."
        ),
    },
    {
        "title": "Mandelic Acid 5% Cream",
        "price": 1495,
        "url": "https://derien.pk/products/mandelic-acid-5-cream",
        "details": (
            "Product page: 5% Mandelic Acid and Allantoin. Described as a gentle AHA cream for sensitive "
            "and acne-prone skin for overnight use."
        ),
    },
    {
        "title": "Mandelic Acid 10% Serum",
        "price": 2795,
        "url": "https://derien.pk/products/de-rien-mandelic-acid-10-serum",
        "details": (
            "Product page: 10% Mandelic Acid and Hyaluronic Acid. Described as a leave-on night serum "
            "for tone and texture / post-acne marks appearance."
        ),
    },
    {
        "title": "Hyaluronic Acid Serum",
        "price": 3250,
        "url": "https://derien.pk/products/hyaluronic-acid-serum",
        "details": (
            "Product page: Hyaluronic Acid and Vitamin B5. Lightweight serum; page mentions 2% Hyaluronic Acid."
        ),
    },
    {
        "title": "Hyaluronic Acid Face Wash",
        "price": 1795,
        "url": "https://derien.pk/products/hyaluronic-acid-foaming-face-wash",
        "details": "De Rien Hyaluronic Acid Face Wash with Vitamin B5.",
    },
    {
        "title": "Niacinamide Serum",
        "price": 3250,
        "url": "https://derien.pk/products/best-niacinamide-serum-for-glowing-skin",
        "details": "Quantity 30ML. Ingredients listed: Niacinamide 10%, Zinc PCA 1%. Suitable for pores/blemish-prone skin (per listing).",
    },
    {
        "title": "Retinol Serum",
        "price": 3250,
        "url": "https://derien.pk/products/retinol-serum",
        "details": "Quantity 30ML. Listing states suitable for all skin types. No strength % published on the scraped product page — do not invent strength.",
    },
    {
        "title": "Salicylic Acid Serum",
        "price": 3250,
        "url": "https://derien.pk/products/salicylic-acid-serum",
        "details": "Quantity 30ML. Ingredients listed: 2% Salicylic Acid, Hyaluronic Acid. For oily and acne-prone skin (per listing).",
    },
    {
        "title": "Vitamin C Serum",
        "price": 3250,
        "url": "https://derien.pk/products/vitamin-c-serum",
        "details": (
            "Quantity 30ML. Ingredients listed include Vitamin C Ethyl Ascorbic Acid and Hyaluronic Acid. "
            "Listing states suitable for all skin types including oily and sensitive."
        ),
    },
    {
        "title": "Vitamin C Face Wash",
        "price": 1495,
        "url": "https://derien.pk/products/vitamin-c-face-wash",
        "details": "Ingredients listed include Vitamin C, Niacinamide, and cleansing base ingredients.",
    },
    {
        "title": "Vitamin C Cream",
        "price": 1150,
        "url": "https://derien.pk/products/vitamin-c-cream",
        "details": "Product page ingredient section was sparse at scrape time — confirm full INCI with brand before detailed ingredient advice.",
    },
    {
        "title": "Glutathione Face Wash",
        "price": 1795,
        "url": "https://derien.pk/products/best-glutathione-and-vitamin-e-face-wash-for-glowing-skin",
        "details": "Product page: Glutathione and Vitamin E beads; described as a gentle daily brightening cleanser.",
    },
    {
        "title": "Glutathione Serum",
        "price": 3750,
        "url": "https://derien.pk/products/best-glutathione-serum-for-glowing-skin",
        "details": (
            "Product page: Glutathione, Alpha Arbutin, Niacinamide and Hyaluronic Acid. "
            "Described as a lightweight brightening serum for evening the look of complexion / dark spots appearance."
        ),
    },
    {
        "title": "Glutathione Cream For Skin",
        "price": 2695,
        "url": "https://derien.pk/products/glutathione-cream",
        "details": "Product page: Glutathione, Vitamin C, Niacinamide and botanical extracts; brightening moisturiser.",
    },
    {
        "title": "Tea Tree Face Wash",
        "price": 1495,
        "url": "https://derien.pk/products/tea-tree-face-wash",
        "details": "Ingredients listed include Neem Extract and Tea Tree Oil plus cleansing base ingredients.",
    },
    {
        "title": "Collagen Cream",
        "price": 3499,
        "url": "https://derien.pk/products/collagen-cream",
        "details": (
            "50ml listing on homepage. Product page: peptide-powered moisturizer described for appearance of "
            "firmness, hydration, elasticity, and radiance. No medical claims."
        ),
    },
    {
        "title": "Daily Moisturizing Lotion With 3 Essential Ceramides & Hyaluronic Acid",
        "price": 2795,
        "url": "https://derien.pk/products/daily-moisturizing-lotion",
        "details": "For normal to dry skin | 256 ml (per listing).",
    },
    {
        "title": "Rice + Ceramides Moisturizing Lotion",
        "price": 2995,
        "url": "https://derien.pk/products/rice-ceramides-moisturizing-lotion",
        "details": "Rice extract, avocado & shea butter | for all skin types | 236 ml (per listing).",
    },
    {
        "title": "Anti Hairfall Shampoo",
        "price": 1895,
        "url": "https://derien.pk/products/anti-hairfall-shampoo",
        "details": "Price listed on storefront. Detailed description was empty at scrape time — escalate ingredient/usage questions.",
    },
    {
        "title": "Anti Dandruff Shampoo",
        "price": 1895,
        "url": "https://derien.pk/products/anti-dandruff-shampoo",
        "details": "Price listed on storefront. Detailed description was empty at scrape time — escalate ingredient/usage questions.",
    },
    {
        "title": "Hair Growth Shampoo",
        "price": 1795,
        "url": "https://derien.pk/products/hair-growth-shampoo",
        "details": "Listing notes 120 ml. Limited description at scrape time — escalate clinical hair-loss questions.",
    },
    {
        "title": "Hair Growth Spray",
        "price": 1995,
        "url": "https://derien.pk/products/hair-growth-spray-50ml",
        "details": "50ml (from listing path). Limited description at scrape time — escalate clinical hair-loss questions.",
    },
]

DERIEN_BUNDLES: list[dict[str, Any]] = [
    {
        "title": "Brightening Bundle",
        "price": 6947,
        "url": "https://derien.pk/products/brightening-products-for-glowing-skin",
        "details": "Bundle listed on storefront; component breakdown incomplete on scraped page.",
    },
    {
        "title": "Anti Aging Bundle",
        "price": 5275,
        "url": "https://derien.pk/products/anti-aging-kit-for-women",
        "details": "Includes Hyaluronic Serum, Hyaluronix Face Wash & Vitamin C Cream (per listing).",
    },
    {
        "title": "Glowing Bundle",
        "price": 5412,
        "url": "https://derien.pk/products/glowing-bundle",
        "details": "Bundle listed; full component list incomplete on scraped page.",
    },
    {
        "title": "Winter Special Bundle",
        "price": 5363,
        "url": "https://derien.pk/products/winter-special-bundle",
        "details": "Bundle listed; full component list incomplete on scraped page.",
    },
    {
        "title": "Night Care Bundle",
        "price": 5451,
        "url": "https://derien.pk/products/night-care-bundle",
        "details": "Includes Retinol Serum, Vitamin C Cream, Glutathione Face Wash (per listing).",
    },
    {
        "title": "Pore Minimizer Bundle",
        "price": 5060,
        "url": "https://derien.pk/products/pore-minimizer-bundle",
        "details": "Includes Niacinamide Serum, Tea Tree Face Wash, Mandelic Acid Face Cream (per listing).",
    },
    {
        "title": "Day Care Bundle",
        "price": 5579,
        "url": "https://derien.pk/products/day-care-bundle",
        "details": "Includes SPF 50 Sunblock, Niacinamide Serum, Hyaluronic Acid Face Wash (per listing).",
    },
    {
        "title": "Anti-Acne Bundle (A)",
        "price": 5060,
        "url": "https://derien.pk/products/anti-acne-bundle",
        "details": "Includes Salicylic Acid Serum, Tea Tree Face Wash, Mandelic Acid Cream (per listing).",
    },
    {
        "title": "Anti-Acne Bundle (B)",
        "price": 4219,
        "url": "https://derien.pk/products/best-anti-acne-skincare-products",
        "details": "Includes Mandelic Acid Serum, Mandelic Acid Cream, Hyaluronic Acid Face Wash (per listing).",
    },
    {
        "title": "Firm & Brightening Bundle",
        "price": 6820,
        "url": "https://derien.pk/products/firming-and-brightening-skincare-bundle",
        "details": "Bundle listed; component breakdown incomplete on scraped page.",
    },
]


async def get_derien_brand(db: AsyncSession) -> Brand | None:
    result = await db.execute(select(Brand).where(Brand.slug == DERIEN_SLUG))
    return result.scalar_one_or_none()


async def ensure_derien_poc(db: AsyncSession, admin_id=None) -> dict[str, Any]:
    """Idempotent: create De Rien POC brand if missing."""
    existing = await get_derien_brand(db)
    if existing is not None:
        return {
            "seeded": False,
            "brand_id": str(existing.id),
            "slug": existing.slug,
            "name": existing.name,
            "message": "De Rien POC brand already present",
        }
    brand = await _create_derien(db)
    await log_activity(
        db,
        action="derien_poc_seeded",
        message="Seeded De Rien Skincare POC brand with approved website knowledge",
        category=ActivityCategory.system,
        brand_id=brand.id,
        admin_id=admin_id,
        meta={"slug": DERIEN_SLUG, "website": DERIEN_WEBSITE},
    )
    return {
        "seeded": True,
        "brand_id": str(brand.id),
        "slug": brand.slug,
        "name": brand.name,
        "message": "De Rien POC brand created",
        "confirmation_needed": _confirmation_flags(),
    }


async def reseed_derien_poc(db: AsyncSession, admin_id) -> dict[str, Any]:
    existing = await get_derien_brand(db)
    if existing is not None:
        await db.execute(delete(Brand).where(Brand.id == existing.id))
        await db.flush()
    brand = await _create_derien(db)
    await log_activity(
        db,
        action="derien_poc_reseeded",
        message="Reseeded De Rien Skincare POC brand",
        category=ActivityCategory.settings,
        brand_id=brand.id,
        admin_id=admin_id,
        meta={"slug": DERIEN_SLUG},
    )
    return {
        "seeded": True,
        "brand_id": str(brand.id),
        "slug": brand.slug,
        "name": brand.name,
        "confirmation_needed": _confirmation_flags(),
    }


def _confirmation_flags() -> list[str]:
    return [
        "Return window conflict on public site: homepage banner says '3 Days Return'; "
        "shipping policy page says returns within 1 day of purchase; refund policy page says "
        "30-day return window AND lists personal care/beauty products as often non-returnable. "
        "Escalate return/refund questions until brand confirms the official rule.",
        "About page body is empty on derien.pk — no brand story approved yet.",
        "Some product pages lack full INCI / usage instructions (e.g. haircare, some creams) — escalate those details.",
        "Retinol serum strength % not published on scraped product page — do not invent.",
        "Order tracking / COD / city coverage beyond 'shipping may take 2-4 days' and free shipping over Rs. 5000 "
        "was not fully documented — escalate specifics.",
        "Support contacts found: info@derien.pk (site footer) and deriensocialmedia@gmail.com (policies). Confirm preferred public contact.",
    ]


async def _create_derien(db: AsyncSession) -> Brand:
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
            "knowledge_source": "https://derien.pk/ public storefront scrape",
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
                "don't use other brands' knowledge."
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

    await _seed_knowledge(db, brand.id)
    await _seed_conversations(db, brand.id)
    await db.flush()
    return brand


async def _seed_knowledge(db: AsyncSession, brand_id) -> None:
    items: list[KnowledgeItem] = []

    items.append(
        KnowledgeItem(
            brand_id=brand_id,
            title="Brand overview (public)",
            content=(
                "De Rien is a skincare and haircare brand selling via https://derien.pk/. "
                "Public Instagram: https://www.instagram.com/derien.pk/ (@derien.pk). "
                "Product categories on the site include face wash, serums, cream, sunscreen, "
                "moisturizing lotions, shampoo, and bundles. "
                "Footer contact shown on site: info@derien.pk. "
                "Policy pages also list deriensocialmedia@gmail.com for support. "
                "About page content was empty at knowledge import — do not invent a brand story."
            ),
            knowledge_type=KnowledgeType.website,
            approval_status=KnowledgeApproval.approved,
            source_url=DERIEN_WEBSITE,
            tags=["derien", "overview"],
            meta={"poc": True},
        )
    )

    items.append(
        KnowledgeItem(
            brand_id=brand_id,
            title="Shipping (from shipping policy page)",
            content=(
                "Source: https://derien.pk/policies/shipping-policy\n"
                "Free standard shipping if order is over Rs. 5000. Shipping may take 2-4 days. "
                "Order tracking: after placing an order, customer receives an email with a tracking link. "
                "Support contact listed on that page: deriensocialmedia@gmail.com "
                "(page text also mentions adding derien.com.pk to the email address book). "
                "COD availability, exact courier, and city-level timelines were not clearly published — escalate those."
            ),
            knowledge_type=KnowledgeType.policy,
            approval_status=KnowledgeApproval.approved,
            source_url="https://derien.pk/policies/shipping-policy",
            tags=["derien", "shipping"],
            meta={"poc": True},
        )
    )

    items.append(
        KnowledgeItem(
            brand_id=brand_id,
            title="Homepage service banners",
            content=(
                "Homepage banners state: Free shipping on all orders above 5000 PKR; "
                "'3 Days Return — Simply return it within 3 days'; Security Payment; 24/7 Support. "
                "IMPORTANT: the '3 Days Return' banner conflicts with other policy pages — see conflict items. "
                "Do not promise a return window until confirmed."
            ),
            knowledge_type=KnowledgeType.faq,
            approval_status=KnowledgeApproval.approved,
            source_url=DERIEN_WEBSITE,
            conflict_flag=True,
            conflict_notes="Homepage 3-day return banner conflicts with shipping (1 day) and refund (30 day / beauty exclusions).",
            tags=["derien", "banner"],
            meta={"poc": True, "needs_confirmation": True},
        )
    )

    items.append(
        KnowledgeItem(
            brand_id=brand_id,
            title="Returns & refunds — CONFLICTING PUBLIC TEXT (escalate)",
            content=(
                "Multiple public statements disagree. Do NOT pick one. Escalate return/refund timing questions.\n\n"
                "A) Homepage banner: 3 days return.\n"
                "B) Shipping policy page: 'Any product may be returned within 1 days of purchase.'\n"
                "C) Refund policy page: 30-day return request window if unused/unworn with tags & original packaging "
                "and proof of purchase; contact deriensocialmedia@gmail.com to start a return; "
                "items sent back without requesting a return are not accepted; "
                "refunds (if approved) to original payment method within 10 business days.\n"
                "D) Refund policy also says personal care goods (such as beauty products) are among item types "
                "that cannot be returned — this may make many De Rien products non-returnable. Confirm with brand.\n"
                "Damages/wrong item: inspect on receipt and contact immediately."
            ),
            knowledge_type=KnowledgeType.policy,
            approval_status=KnowledgeApproval.approved,
            source_url="https://derien.pk/policies/refund-policy",
            conflict_flag=True,
            conflict_notes="Confirm official return window and whether opened beauty products are returnable.",
            tags=["derien", "returns", "conflict"],
            meta={"poc": True, "needs_confirmation": True},
        )
    )

    items.append(
        KnowledgeItem(
            brand_id=brand_id,
            title="Safety & medical boundaries",
            content=(
                "De Rien assistants must not provide medical diagnoses, prescribe treatments, or claim products "
                "cure disease. For pregnancy, breastfeeding, active dermatitis, allergic reaction, or severe acne "
                "under medical care: advise speaking with a qualified clinician and escalate to a human. "
                "Cosmetic product descriptions from the store are about appearance/cosmetic use only."
            ),
            knowledge_type=KnowledgeType.policy,
            approval_status=KnowledgeApproval.approved,
            tags=["derien", "safety"],
            meta={"poc": True},
        )
    )

    for p in DERIEN_PRODUCTS:
        items.append(
            KnowledgeItem(
                brand_id=brand_id,
                title=f"Product: {p['title']}",
                content=(
                    f"Name: {p['title']}\n"
                    f"Listed price: {_pkr(p['price'])} (from derien.pk product JSON)\n"
                    f"URL: {p['url']}\n"
                    f"Details: {p['details']}"
                ),
                knowledge_type=KnowledgeType.product,
                approval_status=KnowledgeApproval.approved,
                source_url=p["url"],
                tags=["derien", "product"],
                meta={"poc": True, "price_pkr": p["price"]},
            )
        )

    for p in DERIEN_BUNDLES:
        items.append(
            KnowledgeItem(
                brand_id=brand_id,
                title=f"Bundle: {p['title']}",
                content=(
                    f"Name: {p['title']}\n"
                    f"Listed price: {_pkr(p['price'])}\n"
                    f"URL: {p['url']}\n"
                    f"Details: {p['details']}"
                ),
                knowledge_type=KnowledgeType.product,
                approval_status=KnowledgeApproval.approved,
                source_url=p["url"],
                tags=["derien", "bundle"],
                meta={"poc": True, "price_pkr": p["price"]},
            )
        )

    for item in items:
        db.add(item)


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
