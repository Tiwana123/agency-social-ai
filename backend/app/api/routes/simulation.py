"""Simulated IG/FB testing lab — inject messages and run AI without Meta."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession
from app.core.config import get_settings
from app.db.brand_scope import get_brand_or_404
from app.db.models import (
    ActivityCategory,
    Brand,
    Conversation,
    KnowledgeApproval,
    KnowledgeItem,
    MessageDirection,
)
from app.services.activity import log_activity
from app.services.ai.usage import usage_tracker
from app.services.automation import process_conversation
from app.services.derien_seed import DERIEN_SLUG, ensure_derien_poc, get_derien_brand, reseed_derien_poc
from app.services.simulation import (
    PRESET_SCENARIOS,
    _price_knowledge_evidence,
    inject_inbound,
    run_preset_suite,
    run_simulated_turn,
)

router = APIRouter(prefix="/simulation", tags=["simulation"])


class InjectRequest(BaseModel):
    brand_id: UUID
    channel: str = Field(description="ig_dm | fb_messenger | ig_comment | fb_comment")
    body: str = Field(min_length=1, max_length=4000)
    customer_name: str | None = None
    customer_username: str | None = None
    customer_key: str | None = None
    prior_messages: list[str] = Field(default_factory=list)
    conversation_id: UUID | None = None
    run_ai: bool = True


class SuiteRequest(BaseModel):
    brand_id: UUID
    scenario_ids: list[str] | None = None


class PrepareDerienRequest(BaseModel):
    reseed: bool = False
    approve_pending_knowledge: bool = True


class RetryRequest(BaseModel):
    conversation_id: UUID
    force: bool = True


@router.get("/scenarios")
async def list_scenarios(_: CurrentAdmin) -> dict[str, Any]:
    return {
        "scenarios": PRESET_SCENARIOS,
        "note": "All scenarios are simulated locally. Meta is never called.",
    }


@router.get("/ai-status")
async def ai_status(_: CurrentAdmin) -> dict[str, Any]:
    """Model + local/provider quota snapshot for the Simulation Lab."""
    from app.services.ai.adapter import any_live_provider_available, fallback_available
    from app.services.ai.usage import tracker_for

    get_settings.cache_clear()
    cfg = get_settings()
    snap = usage_tracker.snapshot()
    gemini_snap = tracker_for("gemini").snapshot()
    live_ok, live_via = any_live_provider_available()
    primary_model = (
        cfg.gemini_model if cfg.ai_provider == "gemini" else cfg.ai_model
    )
    return {
        "provider": cfg.ai_provider,
        "model": primary_model,
        "key_configured": bool(cfg.ai_api_key)
        if cfg.ai_provider != "gemini"
        else bool(cfg.gemini_api_key),
        "using_demo_adapter": cfg.ai_provider == "demo",
        "fallback_provider": cfg.ai_fallback_provider,
        "fallback_configured": fallback_available(),
        "gemini_model": cfg.gemini_model,
        "gemini_key_configured": bool(cfg.gemini_api_key),
        "gemini_rate_limited": gemini_snap.rate_limited,
        "gemini_retry_after_seconds": gemini_snap.retry_after_seconds,
        "live_provider_available": live_ok,
        "live_via": live_via if live_ok else None,
        "local_max_requests_per_minute": cfg.ai_max_requests_per_minute,
        "requests_last_minute": snap.requests_last_minute,
        "requests_today_local_counter": snap.requests_today,
        "rate_limited": snap.rate_limited and not (live_ok and live_via == "gemini"),
        "primary_rate_limited": snap.rate_limited,
        "retry_after_seconds": snap.retry_after_seconds,
        "rate_limit_kind": snap.provider_limit_kind,
        "rate_limit_detail": snap.provider_limit_detail,
        "provider_headers": snap.last_provider_headers,
        "published_free_tier": {
            "model": "openai/gpt-oss-20b",
            "rpm": 10,
            "rpd": 100,
            "tpm": 8000,
            "tpd": 200000,
            "note": (
                "Groq Free Plan org limits (published). Hitting RPD/RPM/TPM returns 429; "
                "with GEMINI_API_KEY set we fall back to free-tier Gemini once; "
                "otherwise we escalate with a holding message and never invent answers."
            ),
        },
        "why_limits_hit_quickly": [
            f"Primary model is {cfg.ai_model} on Groq free tier (~10 RPM / 100 RPD / 8K TPM).",
            f"Local safety cap is {cfg.ai_max_requests_per_minute}/min.",
            "Full suite + prior live tests share the same org daily request budget.",
            "Set GEMINI_API_KEY + AI_FALLBACK_PROVIDER=gemini for a free-tier backup "
            f"(model {cfg.gemini_model}) when Groq is unavailable.",
        ],
    }


@router.post("/inject")
async def inject_message(body: InjectRequest, db: DbSession, admin: CurrentAdmin) -> dict[str, Any]:
    await get_brand_or_404(db, body.brand_id)
    try:
        if body.run_ai:
            result = await run_simulated_turn(
                db,
                brand_id=body.brand_id,
                channel=body.channel,
                body=body.body,
                customer_name=body.customer_name,
                customer_username=body.customer_username,
                customer_key=body.customer_key,
                prior_messages=body.prior_messages or None,
                conversation_id=body.conversation_id,
                run_ai=True,
            )
        else:
            result = await inject_inbound(
                db,
                brand_id=body.brand_id,
                channel=body.channel,
                body=body.body,
                customer_name=body.customer_name,
                customer_username=body.customer_username,
                customer_key=body.customer_key,
                prior_messages=body.prior_messages or None,
                conversation_id=body.conversation_id,
            )
            result = {**result, "ai": None, "simulated": True, "meta_called": False}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await log_activity(
        db,
        action="simulation_lab_run",
        message="Simulation lab inject/run",
        category=ActivityCategory.automation,
        brand_id=body.brand_id,
        admin_id=admin.id,
        meta={"channel": body.channel, "run_ai": body.run_ai, "simulated": True},
    )
    return result


@router.post("/run-suite")
async def run_suite(body: SuiteRequest, db: DbSession, admin: CurrentAdmin) -> dict[str, Any]:
    await get_brand_or_404(db, body.brand_id)
    try:
        result = await run_preset_suite(
            db, brand_id=body.brand_id, scenario_ids=body.scenario_ids
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await log_activity(
        db,
        action="simulation_suite",
        message=f"Simulation suite: {result['passed']}/{result['total']} ran",
        category=ActivityCategory.automation,
        brand_id=body.brand_id,
        admin_id=admin.id,
        meta={"passed": result["passed"], "failed": result["failed"], "simulated": True},
    )
    return result


@router.post("/retry")
async def retry_conversation_ai(
    body: RetryRequest, db: DbSession, admin: CurrentAdmin
) -> dict[str, Any]:
    """Re-run AI on an existing simulated conversation once quota allows.

    Does not invent answers: if still rate-limited, returns rate_limited and leaves
    the thread unchanged (no fake reply).
    """
    result = await db.execute(
        select(Conversation)
        .where(Conversation.id == body.conversation_id)
        .options(selectinload(Conversation.messages))
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    brand = await db.get(Brand, conv.brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="Brand not found")
    brand_settings = brand.settings or {}
    if not (brand.is_demo or brand_settings.get("poc_simulated")):
        raise HTTPException(
            status_code=400,
            detail="Retry is only available for demo/POC simulated brands",
        )

    from app.services.ai.adapter import any_live_provider_available

    live_ok, live_detail = any_live_provider_available()
    snap = usage_tracker.snapshot()
    if not live_ok:
        await log_activity(
            db,
            action="simulation_retry_blocked",
            message="Retry blocked — AI quota not available yet",
            category=ActivityCategory.automation,
            brand_id=conv.brand_id,
            admin_id=admin.id,
            meta={
                "conversation_id": str(conv.id),
                "retry_after_seconds": snap.retry_after_seconds,
                "rate_limit_kind": snap.provider_limit_kind,
            },
        )
        return {
            "status": "rate_limited",
            "outcome_kind": "rate_limited",
            "simulated": True,
            "meta_called": False,
            "conversation_id": str(conv.id),
            "retry_after_seconds": snap.retry_after_seconds,
            "rate_limit_kind": snap.provider_limit_kind,
            "rate_limit_detail": snap.provider_limit_detail
            or live_detail
            or "AI quota unavailable. Wait, then retry — no invented reply was stored.",
            "decision_summary": (
                f"Retry blocked by rate limit ({snap.provider_limit_kind or 'provider'}). "
                f"Try again in ~{snap.retry_after_seconds}s, or add GEMINI_API_KEY for free-tier "
                f"fallback. Meta was NOT called."
            ),
        }

    # Clear takeover so a deliberate lab retry can run
    conv.human_takeover = False
    conv.automation_paused = False
    await db.flush()

    outcome = await process_conversation(db, str(conv.id), force=body.force)
    if "outcome_kind" not in outcome:
        if outcome.get("classification") == "rate_limited":
            outcome["outcome_kind"] = "rate_limited"
        elif outcome.get("status") == "replied":
            outcome["outcome_kind"] = "ai_reply"
        elif outcome.get("status") == "escalated":
            outcome["outcome_kind"] = "escalated"
        else:
            outcome["outcome_kind"] = outcome.get("status") or "unknown"

    inbound = [
        m.body
        for m in sorted(conv.messages, key=lambda x: x.created_at or x.id)
        if m.direction == MessageDirection.inbound
    ]
    last_inbound = inbound[-1] if inbound else ""
    outcome["knowledge_price_evidence"] = _price_knowledge_evidence(
        outcome.get("knowledge_used") or [],
        outcome.get("reply"),
        last_inbound,
    )
    outcome["generated_response"] = outcome.get("reply") or outcome.get("holding_message")
    outcome["conversation_id"] = str(conv.id)
    outcome["simulated"] = True
    outcome["meta_called"] = False
    outcome["retried"] = True

    # Refresh messages for UI
    refreshed = (
        await db.execute(
            select(Conversation)
            .where(Conversation.id == conv.id)
            .options(selectinload(Conversation.messages))
        )
    ).scalar_one()
    msgs = sorted(refreshed.messages, key=lambda m: m.created_at or m.id)
    outcome["messages"] = [
        {
            "id": str(m.id),
            "direction": m.direction.value,
            "sender": m.sender.value,
            "body": m.body,
            "classification": m.classification,
            "hidden": m.is_hidden_comment,
            "meta": m.meta or {},
        }
        for m in msgs[-12:]
    ]
    await log_activity(
        db,
        action="simulation_retry",
        message=f"Simulation retry → {outcome.get('outcome_kind')}",
        category=ActivityCategory.automation,
        brand_id=conv.brand_id,
        admin_id=admin.id,
        meta={"conversation_id": str(conv.id), "outcome": outcome.get("outcome_kind")},
    )
    return outcome


@router.post("/prepare-derien")
async def prepare_derien(
    body: PrepareDerienRequest, db: DbSession, admin: CurrentAdmin
) -> dict[str, Any]:
    """Ensure De Rien POC exists, optionally reseed, and approve pending website knowledge for testing."""
    if body.reseed:
        seed = await reseed_derien_poc(db, admin.id)
    else:
        seed = await ensure_derien_poc(db, admin.id)

    brand = await get_derien_brand(db)
    if brand is None:
        raise HTTPException(status_code=500, detail="De Rien brand missing after seed")

    approved = 0
    if body.approve_pending_knowledge:
        pending = (
            await db.execute(
                select(KnowledgeItem).where(
                    KnowledgeItem.brand_id == brand.id,
                    KnowledgeItem.approval_status.in_(
                        [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
                    ),
                )
            )
        ).scalars().all()
        for item in pending:
            item.approval_status = KnowledgeApproval.approved
            approved += 1
        await db.flush()

    total = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(KnowledgeItem.brand_id == brand.id)
    )
    approved_n = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand.id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    await log_activity(
        db,
        action="simulation_prepare_derien",
        message=f"Prepared De Rien for simulation lab (approved {approved} pending items)",
        category=ActivityCategory.settings,
        brand_id=brand.id,
        admin_id=admin.id,
        meta={"approved_now": approved, "simulated": True},
    )
    return {
        "brand_id": str(brand.id),
        "slug": DERIEN_SLUG,
        "name": brand.name,
        "seed": seed,
        "knowledge_total": int(total or 0),
        "knowledge_approved": int(approved_n or 0),
        "newly_approved": approved,
        "note": (
            "De Rien ready for Simulation Lab. All delivery remains simulated (poc_local). "
            "Meta is not connected and will not be called."
        ),
    }


@router.get("/brands")
async def simulatable_brands(db: DbSession, _: CurrentAdmin) -> dict[str, Any]:
    result = await db.execute(select(Brand).order_by(Brand.name.asc()))
    brands = []
    for b in result.scalars().all():
        settings = b.settings or {}
        if b.is_demo or settings.get("poc_simulated"):
            brands.append(
                {
                    "id": str(b.id),
                    "name": b.name,
                    "slug": b.slug,
                    "is_demo": b.is_demo,
                    "poc_simulated": bool(settings.get("poc_simulated")),
                }
            )
    return {"items": brands}
