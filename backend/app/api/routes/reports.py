from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentAdmin, DbSession
from app.db.brand_scope import get_brand_or_404
from app.db.models import (
    Conversation,
    Escalation,
    EscalationStatus,
    KnowledgeApproval,
    KnowledgeItem,
    Message,
    MessageSender,
)

router = APIRouter()


@router.get("/reports")
async def agency_reports(db: DbSession, _: CurrentAdmin) -> dict:
    return await _stats(db, brand_id=None)


@router.get("/brands/{brand_id}/reports")
async def brand_reports(brand_id: UUID, db: DbSession, _: CurrentAdmin) -> dict:
    await get_brand_or_404(db, brand_id)
    return await _stats(db, brand_id=brand_id)


async def _stats(db: DbSession, brand_id: UUID | None) -> dict:
    async def count_model(model):
        q = select(func.count()).select_from(model)
        if brand_id is not None and hasattr(model, "brand_id"):
            q = q.where(model.brand_id == brand_id)
        return await db.scalar(q) or 0

    msg_ai = select(func.count()).select_from(Message).where(Message.sender == MessageSender.ai)
    msg_human = select(func.count()).select_from(Message).where(Message.sender == MessageSender.human)
    open_esc = select(func.count()).select_from(Escalation).where(
        Escalation.status.in_([EscalationStatus.open, EscalationStatus.in_progress])
    )
    unread_q = select(func.count()).select_from(Conversation).where(Conversation.is_unread.is_(True))
    unanswered_q = select(func.count()).select_from(Conversation).where(
        Conversation.is_unanswered.is_(True)
    )
    pending_k = select(func.count()).select_from(KnowledgeItem).where(
        KnowledgeItem.approval_status.in_(
            [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
        )
    )
    conflicts = select(func.count()).select_from(KnowledgeItem).where(
        KnowledgeItem.conflict_flag.is_(True)
    )
    if brand_id is not None:
        msg_ai = msg_ai.where(Message.brand_id == brand_id)
        msg_human = msg_human.where(Message.brand_id == brand_id)
        open_esc = open_esc.where(Escalation.brand_id == brand_id)
        unread_q = unread_q.where(Conversation.brand_id == brand_id)
        unanswered_q = unanswered_q.where(Conversation.brand_id == brand_id)
        pending_k = pending_k.where(KnowledgeItem.brand_id == brand_id)
        conflicts = conflicts.where(KnowledgeItem.brand_id == brand_id)

    since = datetime.now(timezone.utc) - timedelta(hours=24)
    ai_24 = select(func.count()).select_from(Message).where(
        Message.sender == MessageSender.ai, Message.created_at >= since
    )
    esc_24 = select(func.count()).select_from(Escalation).where(Escalation.created_at >= since)
    if brand_id is not None:
        ai_24 = ai_24.where(Message.brand_id == brand_id)
        esc_24 = esc_24.where(Escalation.brand_id == brand_id)

    return {
        "brand_id": str(brand_id) if brand_id else None,
        "conversations": await count_model(Conversation),
        "messages": await count_model(Message),
        "ai_replies": await db.scalar(msg_ai) or 0,
        "human_replies": await db.scalar(msg_human) or 0,
        "open_escalations": await db.scalar(open_esc) or 0,
        "knowledge_items": await count_model(KnowledgeItem),
        "pending_knowledge": await db.scalar(pending_k) or 0,
        "knowledge_conflicts": await db.scalar(conflicts) or 0,
        "unread": await db.scalar(unread_q) or 0,
        "unanswered": await db.scalar(unanswered_q) or 0,
        "last_24h": {
            "ai_replies": await db.scalar(ai_24) or 0,
            "new_escalations": await db.scalar(esc_24) or 0,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
