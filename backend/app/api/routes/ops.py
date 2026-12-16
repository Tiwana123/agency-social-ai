"""Agency ops API for Grok Bot (and similar assistants).

Read tools: admin session OR OPS_API_TOKEN.
Write/consequential actions require confirm=true.
Does not replace Groq/Gemini as the customer-message engine.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.security import hash_token
from app.db.brand_scope import get_brand_or_404
from app.db.models import (
    ActivityCategory,
    Admin,
    Brand,
    Conversation,
    Escalation,
    EscalationStatus,
    KnowledgeApproval,
    KnowledgeItem,
    Message,
    MessageDirection,
    MessageSender,
    Session,
)
from app.services.activity import log_activity
from app.services.quality import evaluate_ai_reply

router = APIRouter(prefix="/ops", tags=["ops"])


async def _admin_from_session(db: DbSession, session_token: str | None) -> Admin:
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Ops auth required")
    token_hash = hash_token(session_token)
    result = await db.execute(
        select(Session).where(Session.token_hash == token_hash, Session.revoked_at.is_(None))
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    now = datetime.now(timezone.utc)
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    admin = (
        await db.execute(select(Admin).where(Admin.id == session.admin_id, Admin.is_active.is_(True)))
    ).scalar_one_or_none()
    if admin is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin inactive")
    return admin


async def get_ops_actor(
    request: Request,
    db: DbSession,
    authorization: str | None = Header(default=None),
    x_ops_token: str | None = Header(default=None, alias="X-Ops-Token"),
) -> Admin | str:
    settings = get_settings()
    token = (x_ops_token or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    expected = (settings.ops_api_token or "").strip()
    if expected and token and secrets.compare_digest(token, expected):
        return "ops_token"
    session_token = request.cookies.get(settings.session_cookie_name)
    return await _admin_from_session(db, session_token)


@router.get("/overview")
async def ops_overview(db: DbSession, _: Admin | str = Depends(get_ops_actor)) -> dict:
    brands = (await db.execute(select(Brand).order_by(Brand.name))).scalars().all()
    open_esc = await db.scalar(
        select(func.count())
        .select_from(Escalation)
        .where(Escalation.status.in_([EscalationStatus.open, EscalationStatus.in_progress]))
    )
    unanswered = await db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.is_unanswered.is_(True))
    )
    pending_knowledge = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.approval_status.in_(
                [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
            )
        )
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "brands": [
            {
                "id": str(b.id),
                "name": b.name,
                "slug": b.slug,
                "status": b.status.value if hasattr(b.status, "value") else str(b.status),
                "is_demo": b.is_demo,
                "poc_simulated": bool((b.settings or {}).get("poc_simulated")),
            }
            for b in brands
        ],
        "open_escalations": open_esc or 0,
        "unanswered_conversations": unanswered or 0,
        "pending_knowledge": pending_knowledge or 0,
        "note": (
            "Grok Bot ops layer — customer replies still use Groq/Gemini. "
            "Consequential writes require confirm=true."
        ),
    }


@router.get("/escalations")
async def ops_escalations(
    db: DbSession,
    _: Admin | str = Depends(get_ops_actor),
    brand_id: UUID | None = None,
    limit: int = 25,
) -> dict:
    q = (
        select(Escalation)
        .where(Escalation.status.in_([EscalationStatus.open, EscalationStatus.in_progress]))
        .order_by(Escalation.created_at.desc())
        .limit(min(limit, 100))
    )
    if brand_id is not None:
        q = q.where(Escalation.brand_id == brand_id)
    rows = (await db.execute(q)).scalars().all()
    return {
        "items": [
            {
                "id": str(e.id),
                "brand_id": str(e.brand_id),
                "conversation_id": str(e.conversation_id) if e.conversation_id else None,
                "status": e.status.value,
                "priority": e.priority,
                "reason": e.reason,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in rows
        ]
    }


@router.get("/unanswered")
async def ops_unanswered(
    db: DbSession,
    _: Admin | str = Depends(get_ops_actor),
    brand_id: UUID | None = None,
    limit: int = 25,
) -> dict:
    q = (
        select(Conversation)
        .where(Conversation.is_unanswered.is_(True))
        .order_by(Conversation.last_message_at.desc().nullslast())
        .limit(min(limit, 100))
    )
    if brand_id is not None:
        q = q.where(Conversation.brand_id == brand_id)
    rows = (await db.execute(q)).scalars().all()
    return {
        "items": [
            {
                "id": str(c.id),
                "brand_id": str(c.brand_id),
                "channel": c.channel.value if hasattr(c.channel, "value") else str(c.channel),
                "customer_name": c.customer_name,
                "customer_username": c.customer_username,
                "human_takeover": c.human_takeover,
                "automation_paused": c.automation_paused,
                "last_message_at": c.last_message_at.isoformat() if c.last_message_at else None,
            }
            for c in rows
        ]
    }


@router.get("/pending-knowledge")
async def ops_pending_knowledge(
    db: DbSession,
    _: Admin | str = Depends(get_ops_actor),
    brand_id: UUID | None = None,
    limit: int = 25,
) -> dict:
    q = (
        select(KnowledgeItem)
        .where(
            KnowledgeItem.approval_status.in_(
                [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
            )
        )
        .order_by(KnowledgeItem.updated_at.desc())
        .limit(min(limit, 100))
    )
    if brand_id is not None:
        q = q.where(KnowledgeItem.brand_id == brand_id)
    rows = (await db.execute(q)).scalars().all()
    return {
        "items": [
            {
                "id": str(k.id),
                "brand_id": str(k.brand_id),
                "title": k.title,
                "approval_status": k.approval_status.value,
                "knowledge_type": k.knowledge_type.value
                if hasattr(k.knowledge_type, "value")
                else str(k.knowledge_type),
                "source_url": k.source_url,
                "conflict_flag": k.conflict_flag,
                "conflict_notes": k.conflict_notes,
                "updated_at": k.updated_at.isoformat() if k.updated_at else None,
            }
            for k in rows
        ],
        "approval_policy": "Human must approve in Knowledge Centre or via confirm=true",
    }


@router.get("/daily-report")
async def ops_daily_report(
    db: DbSession,
    _: Admin | str = Depends(get_ops_actor),
    brand_id: UUID | None = None,
) -> dict:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    msg_q = select(Message).where(Message.created_at >= since)
    if brand_id is not None:
        await get_brand_or_404(db, brand_id)
        msg_q = msg_q.where(Message.brand_id == brand_id)
    messages = list((await db.execute(msg_q)).scalars().all())

    ai_msgs = [m for m in messages if m.sender == MessageSender.ai]
    human_msgs = [m for m in messages if m.sender == MessageSender.human]
    inbound = [m for m in messages if m.direction == MessageDirection.inbound]

    quality_samples = []
    for m in ai_msgs[-20:]:
        meta = m.meta or {}
        ai_meta = meta.get("ai") if isinstance(meta.get("ai"), dict) else {}
        knowledge_used = ai_meta.get("knowledge_used")
        if not isinstance(knowledge_used, list):
            knowledge_used = (
                meta.get("knowledge_used") if isinstance(meta.get("knowledge_used"), list) else []
            )
        q = evaluate_ai_reply(
            reply=m.body,
            classification=m.classification or str(ai_meta.get("classification") or ""),
            confidence=float(m.confidence or ai_meta.get("confidence") or 0),
            knowledge_used=knowledge_used,
            should_escalate=False,
        )
        quality_samples.append({"message_id": str(m.id), "brand_id": str(m.brand_id), **q})

    esc_q = select(func.count()).select_from(Escalation).where(Escalation.created_at >= since)
    if brand_id is not None:
        esc_q = esc_q.where(Escalation.brand_id == brand_id)
    new_esc = await db.scalar(esc_q) or 0

    weak = [s for s in quality_samples if not s.get("ok")]
    return {
        "window_hours": 24,
        "brand_id": str(brand_id) if brand_id else None,
        "inbound_messages": len(inbound),
        "ai_replies": len(ai_msgs),
        "human_replies": len(human_msgs),
        "new_escalations": new_esc,
        "quality_samples_checked": len(quality_samples),
        "quality_flags": weak[:10],
        "avg_quality_score": round(
            sum(s["score"] for s in quality_samples) / len(quality_samples), 2
        )
        if quality_samples
        else None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


class ApproveKnowledgeRequest(BaseModel):
    knowledge_id: UUID
    confirm: bool = Field(False, description="Must be true for consequential approval")


@router.post("/approve-knowledge")
async def ops_approve_knowledge(
    body: ApproveKnowledgeRequest,
    db: DbSession,
    actor: Admin | str = Depends(get_ops_actor),
) -> dict:
    if not body.confirm:
        raise HTTPException(
            status_code=400,
            detail="Set confirm=true to approve knowledge (human-gated)",
        )
    item = await db.get(KnowledgeItem, body.knowledge_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Knowledge item not found")
    item.approval_status = KnowledgeApproval.approved
    await db.flush()
    admin_id = actor.id if isinstance(actor, Admin) else None
    await log_activity(
        db,
        action="ops_knowledge_approved",
        message=f"Ops approved knowledge: {item.title}",
        category=ActivityCategory.knowledge,
        brand_id=item.brand_id,
        admin_id=admin_id,
        meta={"knowledge_id": str(item.id), "via": "ops_api"},
    )
    return {"status": "approved", "id": str(item.id), "title": item.title}


@router.get("/capabilities")
async def ops_capabilities(_: Admin | str = Depends(get_ops_actor)) -> dict:
    return {
        "customer_reply_engine": "groq_primary_gemini_fallback",
        "grok_bot_role": "agency_ops_assistant_only",
        "read_tools": [
            "GET /api/ops/overview",
            "GET /api/ops/escalations",
            "GET /api/ops/unanswered",
            "GET /api/ops/pending-knowledge",
            "GET /api/ops/daily-report",
            "GET /api/system/health",
        ],
        "write_tools_human_gated": [
            "POST /api/ops/approve-knowledge (confirm=true required)",
        ],
        "forbidden": [
            "Sending customer Instagram/Facebook replies from Grok Bot",
            "Bypassing knowledge approval without confirm=true",
            "Replacing Groq/Gemini reply path",
        ],
        "auth": "Admin session cookie OR Authorization: Bearer OPS_API_TOKEN",
        "meta_live": False,
        "integration_status": "prepared",
        "remaining_for_grok_bot": [
            "Set OPS_API_TOKEN in gitignored .env",
            "Point Grok Bot MCP/plugin or routine at these HTTPS endpoints",
            "Human must provide Bot access/credentials outside this repo",
        ],
    }
