"""System health and readiness for ops / Grok Bot (no secrets)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text

from app.api.deps import DbSession
from app.api.routes.ops import get_ops_actor
from app.core.config import get_settings
from app.db.models import Admin, Brand, Escalation, EscalationStatus, KnowledgeApproval, KnowledgeItem
from app.services import meta_oauth
from app.services.ai.adapter import any_live_provider_available, fallback_available
from app.services.ai.usage import tracker_for, usage_tracker

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
async def system_health(
    db: DbSession,
    _: Admin | str = Depends(get_ops_actor),
) -> dict:
    """Ops health snapshot — admin session or OPS_API_TOKEN (no API keys)."""
    settings = get_settings()
    db_ok = True
    redis_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        db_ok = False
        db_error = str(exc)[:200]
    else:
        db_error = None

    try:
        from redis.asyncio import from_url as redis_from_url

        r = redis_from_url(settings.redis_url)
        await r.ping()
        await r.aclose()
    except Exception as exc:  # noqa: BLE001
        redis_ok = False
        redis_error = str(exc)[:200]
    else:
        redis_error = None

    open_esc = await db.scalar(
        select(func.count())
        .select_from(Escalation)
        .where(Escalation.status.in_([EscalationStatus.open, EscalationStatus.in_progress]))
    )
    brands = await db.scalar(select(func.count()).select_from(Brand))
    pending_knowledge = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.approval_status.in_(
                [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
            )
        )
    )

    live_ok, live_via = any_live_provider_available()
    groq_snap = usage_tracker.snapshot()
    gemini_snap = tracker_for("gemini").snapshot()

    status = "ok" if db_ok and redis_ok else "degraded"
    return {
        "status": status,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "database": {"ok": db_ok, "error": db_error},
        "redis": {"ok": redis_ok, "error": redis_error},
        "meta": {
            "app_configured": meta_oauth.oauth_configured(),
            "live_messaging": False,
            "note": "Live Meta connect is pending authorized Developer App — do not claim live delivery",
        },
        "ai": {
            "provider": settings.ai_provider,
            "fallback_provider": settings.ai_fallback_provider,
            "fallback_configured": fallback_available(),
            "live_provider_available": live_ok,
            "live_via": live_via if live_ok else None,
            "groq_rate_limited": groq_snap.rate_limited,
            "gemini_rate_limited": gemini_snap.rate_limited,
            "using_demo": settings.ai_provider == "demo",
        },
        "counts": {
            "brands": brands or 0,
            "open_escalations": open_esc or 0,
            "pending_knowledge": pending_knowledge or 0,
        },
    }
