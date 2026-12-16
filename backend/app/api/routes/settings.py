from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from app.api.deps import CurrentAdmin, DbSession
from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.db.models import AIPersonality, ActivityCategory, Admin, KnowledgeItem
from app.schemas.auth import AdminOut
from app.schemas.common import MessageResponse
from app.services.activity import log_activity
from app.services.demo_seed import (
    demo_brand_count,
    ensure_demo_data,
    list_demo_brands,
    remove_all_demo_data,
    reseed_demo_data,
)
from app.services.derien_seed import (
    DERIEN_INSTAGRAM,
    DERIEN_SLUG,
    DERIEN_WEBSITE,
    ensure_derien_poc,
    get_derien_brand,
    reseed_derien_poc,
)
from app.services import meta_oauth
from app.services.ai import usage_tracker

router = APIRouter(prefix="/settings")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class AppConfigOut(BaseModel):
    app_name: str
    app_env: str
    frontend_url: str
    meta_configured: bool
    meta_redirect_uri: str
    meta_webhook_verify_token_set: bool
    ai_provider: str
    ai_model: str
    ai_key_configured: bool
    ai_using_demo_adapter: bool
    ai_fallback_provider: str = "none"
    ai_fallback_configured: bool = False
    gemini_model: str = ""
    gemini_key_configured: bool = False
    ai_requests_last_minute: int = 0
    ai_requests_today: int = 0
    ai_rate_limited: bool = False
    ai_retry_after_seconds: int = 0
    ai_rate_limit_kind: str | None = None
    ai_rate_limit_detail: str | None = None
    ai_max_requests_per_minute: int = 0
    # Published Groq Free Plan ceilings for the configured chat model (org-level)
    ai_provider_free_tier_rpm: int = 10
    ai_provider_free_tier_rpd: int = 100
    ai_provider_free_tier_tpm: int = 8000
    smtp_configured: bool
    escalation_notify_email: EmailStr | str
    seed_demo_data: bool
    demo_brand_count: int = 0


class MetaSetupOut(BaseModel):
    configured: bool
    app_id_set: bool
    app_secret_set: bool
    redirect_uri: str
    webhook_url: str
    webhook_verify_token_set: bool
    api_version: str
    scopes: list[str]
    steps: list[str]


class DemoStatusOut(BaseModel):
    demo_brand_count: int
    brands: list[dict]
    seed_enabled: bool
    note: str


@router.get("/app-config", response_model=AppConfigOut)
async def app_config(db: DbSession, _: CurrentAdmin) -> AppConfigOut:
    from app.services.ai.adapter import fallback_available

    settings = get_settings()
    count = await demo_brand_count(db)
    using_demo = settings.ai_provider == "demo"
    snap = usage_tracker.snapshot()
    primary_model = (
        settings.gemini_model if settings.ai_provider == "gemini" else settings.ai_model
    )
    primary_key = (
        bool(settings.gemini_api_key)
        if settings.ai_provider == "gemini"
        else bool(settings.ai_api_key)
    )
    return AppConfigOut(
        app_name=settings.app_name,
        app_env=settings.app_env,
        frontend_url=settings.frontend_url,
        meta_configured=meta_oauth.oauth_configured(),
        meta_redirect_uri=settings.meta_redirect_uri,
        meta_webhook_verify_token_set=bool(settings.meta_webhook_verify_token),
        ai_provider=settings.ai_provider,
        ai_model=primary_model,
        ai_key_configured=primary_key,
        ai_using_demo_adapter=using_demo,
        ai_fallback_provider=settings.ai_fallback_provider,
        ai_fallback_configured=fallback_available(),
        gemini_model=settings.gemini_model,
        gemini_key_configured=bool(settings.gemini_api_key),
        ai_requests_last_minute=snap.requests_last_minute,
        ai_requests_today=snap.requests_today,
        ai_rate_limited=snap.rate_limited,
        ai_retry_after_seconds=snap.retry_after_seconds,
        ai_rate_limit_kind=snap.provider_limit_kind,
        ai_rate_limit_detail=snap.provider_limit_detail,
        ai_max_requests_per_minute=settings.ai_max_requests_per_minute,
        ai_provider_free_tier_rpm=10,
        ai_provider_free_tier_rpd=100,
        ai_provider_free_tier_tpm=8000,
        smtp_configured=bool(settings.smtp_host),
        escalation_notify_email=settings.escalation_notify_email,
        seed_demo_data=settings.seed_demo_data,
        demo_brand_count=count,
    )


@router.get("/meta-setup", response_model=MetaSetupOut)
async def meta_setup(_: CurrentAdmin) -> MetaSetupOut:
    settings = get_settings()
    webhook_url = f"{settings.app_base_url.rstrip('/')}/api/meta/webhook"
    steps = [
        "Go to https://developers.facebook.com/apps and sign in.",
        "Click Create App → choose Business (or Other → Business) → name it (e.g. A-clan Social AI).",
        "In App settings → Basic, copy App ID and App Secret.",
        f"Put them in your server .env as META_APP_ID and META_APP_SECRET. Restart API + worker.",
        f"Under Facebook Login → Settings, add Valid OAuth Redirect URI exactly: {settings.meta_redirect_uri}",
        f"Under Webhooks, set Callback URL to: {webhook_url}",
        "Set Verify Token to the same value as META_WEBHOOK_VERIFY_TOKEN in .env.",
        "Subscribe the Page to messages / messaging / feed (comments) fields as needed.",
        "In Development mode, add testers / test Pages. App Review is required before live non-test users.",
        "In the app: Brands → open a real (non-demo) brand → Social Accounts → Connect with Meta → select Page + Instagram.",
        "When ready for real clients, remove demo brands in Settings → Demo data (safe; does not delete real brands).",
    ]
    verify = (settings.meta_webhook_verify_token or "").strip()
    return MetaSetupOut(
        configured=meta_oauth.oauth_configured(),
        app_id_set=bool(settings.meta_app_id),
        app_secret_set=bool(settings.meta_app_secret),
        redirect_uri=settings.meta_redirect_uri,
        webhook_url=webhook_url,
        webhook_verify_token_set=bool(verify)
        and verify.lower() not in {"change-me-webhook-verify-token", "change-me"},
        api_version=settings.meta_api_version,
        scopes=settings.meta_scopes_list,
        steps=steps,
    )


@router.get("/demo", response_model=DemoStatusOut)
async def demo_status(db: DbSession, _: CurrentAdmin) -> DemoStatusOut:
    settings = get_settings()
    brands = await list_demo_brands(db)
    return DemoStatusOut(
        demo_brand_count=len(brands),
        brands=[{"id": str(b.id), "name": b.name, "slug": b.slug} for b in brands],
        seed_enabled=settings.seed_demo_data and not settings.is_production,
        note=(
            "Demo brands are fictional and tagged is_demo=true. "
            "Removing them never deletes real client brands."
        ),
    )


@router.post("/demo/seed")
async def seed_demo(db: DbSession, admin: CurrentAdmin) -> dict:
    result = await ensure_demo_data(db)
    await log_activity(
        db,
        action="demo_seed_requested",
        message="Admin requested demo seed",
        category=ActivityCategory.settings,
        admin_id=admin.id,
    )
    return result


@router.post("/demo/reseed")
async def reseed_demo(db: DbSession, admin: CurrentAdmin) -> dict:
    """Remove all demo brands then recreate the fictional set."""
    return await reseed_demo_data(db, admin.id)


class DerienStatusOut(BaseModel):
    present: bool
    brand_id: str | None = None
    name: str | None = None
    slug: str = DERIEN_SLUG
    website: str = DERIEN_WEBSITE
    instagram: str = DERIEN_INSTAGRAM
    knowledge_count: int = 0
    approved_knowledge_count: int = 0
    pending_knowledge_count: int = 0
    knowledge_sources: list[dict] = []
    personality_name: str | None = None
    confirmation_needed: list[str] = []
    poc_simulated: bool = True
    note: str


@router.get("/derien-poc", response_model=DerienStatusOut)
async def derien_poc_status(db: DbSession, _: CurrentAdmin) -> DerienStatusOut:
    from app.db.models import BrandKnowledgeSource, KnowledgeApproval

    brand = await get_derien_brand(db)
    if brand is None:
        return DerienStatusOut(
            present=False,
            confirmation_needed=[],
            note="De Rien POC brand not seeded yet.",
        )
    k_count = await db.scalar(
        select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.brand_id == brand.id)
    )
    approved_count = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand.id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    pending_count = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand.id,
            KnowledgeItem.approval_status.in_(
                [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
            ),
        )
    )
    sources = (
        await db.execute(
            select(BrandKnowledgeSource).where(BrandKnowledgeSource.brand_id == brand.id)
        )
    ).scalars().all()
    personality = (
        await db.execute(select(AIPersonality).where(AIPersonality.brand_id == brand.id))
    ).scalar_one_or_none()
    settings = brand.settings or {}
    return DerienStatusOut(
        present=True,
        brand_id=str(brand.id),
        name=brand.name,
        slug=brand.slug,
        knowledge_count=int(k_count or 0),
        approved_knowledge_count=int(approved_count or 0),
        pending_knowledge_count=int(pending_count or 0),
        knowledge_sources=[
            {
                "id": str(s.id),
                "kind": s.kind.value,
                "status": s.status.value,
                "url": s.url,
                "label": s.label,
                "last_refreshed_at": s.last_refreshed_at.isoformat() if s.last_refreshed_at else None,
            }
            for s in sources
        ],
        personality_name=personality.display_name if personality else None,
        confirmation_needed=list(settings.get("confirmation_needed") or []),
        poc_simulated=bool(settings.get("poc_simulated", True)),
        note=(
            "De Rien is a real client POC brand (is_demo=false) with simulated social accounts "
            "until Meta is connected. Website knowledge is extracted dynamically into the "
            "Knowledge Centre and must be approved before Groq uses it. Instagram source awaits Meta."
        ),
    )


@router.post("/derien-poc/seed")
async def seed_derien_poc(db: DbSession, admin: CurrentAdmin) -> dict:
    return await ensure_derien_poc(db, admin.id)


@router.post("/derien-poc/reseed")
async def reseed_derien_poc_route(db: DbSession, admin: CurrentAdmin) -> dict:
    return await reseed_derien_poc(db, admin.id)


@router.delete("/demo", response_model=MessageResponse)
async def delete_demo(db: DbSession, admin: CurrentAdmin) -> MessageResponse:
    """Safe removal: deletes only is_demo brands and cascaded demo data."""
    result = await remove_all_demo_data(db, admin.id)
    return MessageResponse(
        message=f"Removed {result['removed']} demo brand(s). Real brands untouched.",
        detail=result,
    )


@router.post("/change-password", response_model=AdminOut)
async def change_password(
    body: ChangePasswordRequest, db: DbSession, admin: CurrentAdmin
) -> AdminOut:
    from datetime import datetime, timezone

    from app.core.startup_checks import validate_password_strength
    from app.db.models import Session as AdminSession

    if not verify_password(body.current_password, admin.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password incorrect")
    try:
        validate_password_strength(body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    result = await db.execute(select(Admin).where(Admin.id == admin.id))
    row = result.scalar_one()
    row.password_hash = hash_password(body.new_password)
    # Revoke all sessions for this admin (forces re-login everywhere)
    sessions = (
        await db.execute(
            select(AdminSession).where(
                AdminSession.admin_id == admin.id, AdminSession.revoked_at.is_(None)
            )
        )
    ).scalars().all()
    now = datetime.now(timezone.utc)
    for s in sessions:
        s.revoked_at = now
    await db.flush()
    await log_activity(
        db,
        action="password_changed",
        message="Admin password changed; all sessions revoked",
        category=ActivityCategory.settings,
        admin_id=admin.id,
    )
    return AdminOut.model_validate(row)
