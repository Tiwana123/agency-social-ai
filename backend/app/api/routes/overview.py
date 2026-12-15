from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentAdmin, DbSession
from app.db.models import Conversation, Escalation, EscalationStatus, Message
from app.services.brands import brand_counts

router = APIRouter()


@router.get("/overview")
async def overview(db: DbSession, _: CurrentAdmin) -> dict:
    counts = await brand_counts(db)
    unread = await db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.is_unread.is_(True))
    ) or 0
    unanswered = await db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.is_unanswered.is_(True))
    ) or 0
    open_escalations = await db.scalar(
        select(func.count())
        .select_from(Escalation)
        .where(Escalation.status.in_([EscalationStatus.open, EscalationStatus.in_progress]))
    ) or 0
    messages_total = await db.scalar(select(func.count()).select_from(Message)) or 0
    return {
        **counts,
        "unread_conversations": unread,
        "unanswered_conversations": unanswered,
        "open_escalations": open_escalations,
        "messages_total": messages_total,
    }
