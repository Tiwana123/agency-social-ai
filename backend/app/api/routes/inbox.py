from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession
from app.db.brand_scope import assert_same_brand, get_brand_or_404
from app.db.models import (
    ActivityCategory,
    Conversation,
    Message,
    MessageDirection,
    MessageSender,
)
from app.schemas.common import Paginated
from app.schemas.inbox import ConversationOut, MessageOut, ReplyRequest, TakeoverRequest
from app.services.activity import log_activity
from app.services.automation import process_conversation
from app.services.meta_send import send_outbound_message

router = APIRouter()


class ProcessAIRequest(BaseModel):
    force: bool = Field(
        default=True,
        description="Skip grouping window wait so demo/manual runs process immediately",
    )


@router.get("/inbox", response_model=Paginated[ConversationOut])
async def unified_inbox(
    db: DbSession,
    _: CurrentAdmin,
    brand_id: UUID | None = None,
    unread: bool | None = None,
    unanswered: bool | None = None,
    channel: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Paginated[ConversationOut]:
    q = select(Conversation)
    if brand_id:
        await get_brand_or_404(db, brand_id)
        q = q.where(Conversation.brand_id == brand_id)
    if unread is not None:
        q = q.where(Conversation.is_unread.is_(unread))
    if unanswered is not None:
        q = q.where(Conversation.is_unanswered.is_(unanswered))
    if channel:
        q = q.where(Conversation.channel == channel)
    q = q.order_by(Conversation.last_message_at.desc().nullslast()).limit(limit).offset(offset)
    result = await db.execute(q)
    items = list(result.scalars().all())
    count_q = select(Conversation)
    if brand_id:
        count_q = count_q.where(Conversation.brand_id == brand_id)
    if unread is not None:
        count_q = count_q.where(Conversation.is_unread.is_(unread))
    if unanswered is not None:
        count_q = count_q.where(Conversation.is_unanswered.is_(unanswered))
    total = len((await db.execute(count_q)).scalars().all())
    return Paginated(
        items=[ConversationOut.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/brands/{brand_id}/conversations", response_model=Paginated[ConversationOut])
async def brand_conversations(
    brand_id: UUID,
    db: DbSession,
    _: CurrentAdmin,
    limit: int = 50,
    offset: int = 0,
) -> Paginated[ConversationOut]:
    return await unified_inbox(
        db=db, _=_, brand_id=brand_id, unread=None, unanswered=None, channel=None, limit=limit, offset=offset
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: UUID, db: DbSession, _: CurrentAdmin, brand_id: UUID | None = None
) -> ConversationOut:
    result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if brand_id:
        assert_same_brand(conv.brand_id, brand_id)
    return ConversationOut.model_validate(conv)


@router.get("/conversations/{conversation_id}/messages", response_model=Paginated[MessageOut])
async def list_messages(
    conversation_id: UUID,
    db: DbSession,
    _: CurrentAdmin,
    limit: int = 100,
    offset: int = 0,
) -> Paginated[MessageOut]:
    result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # Brand isolation: messages must match conversation brand_id
    mq = (
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.brand_id == conv.brand_id)
        .order_by(Message.created_at.asc())
        .limit(limit)
        .offset(offset)
    )
    messages = list((await db.execute(mq)).scalars().all())
    conv.is_unread = False
    await db.flush()
    return Paginated(
        items=[MessageOut.model_validate(m) for m in messages],
        total=len(messages),
        limit=limit,
        offset=offset,
    )


@router.post("/conversations/{conversation_id}/reply", response_model=MessageOut)
async def reply(
    conversation_id: UUID, body: ReplyRequest, db: DbSession, admin: CurrentAdmin
) -> MessageOut:
    result = await db.execute(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(selectinload(Conversation.messages))
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    send_result = await send_outbound_message(db, conv, body.body)
    msg = Message(
        brand_id=conv.brand_id,
        conversation_id=conv.id,
        external_id=send_result.get("external_id"),
        direction=MessageDirection.outbound,
        sender=MessageSender.human,
        channel=conv.channel,
        body=body.body,
        meta=send_result,
    )
    db.add(msg)
    conv.is_unanswered = False
    conv.is_unread = False
    await db.flush()
    await log_activity(
        db,
        action="human_reply",
        message="Human replied in conversation",
        category=ActivityCategory.inbox,
        brand_id=conv.brand_id,
        admin_id=admin.id,
        meta={"conversation_id": str(conv.id)},
    )
    return MessageOut.model_validate(msg)


@router.post("/conversations/{conversation_id}/takeover", response_model=ConversationOut)
async def takeover(
    conversation_id: UUID, body: TakeoverRequest, db: DbSession, admin: CurrentAdmin
) -> ConversationOut:
    result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    conv.human_takeover = body.human_takeover
    conv.automation_paused = body.human_takeover
    await db.flush()
    await log_activity(
        db,
        action="takeover" if body.human_takeover else "resume_automation",
        message=(
            "Human takeover enabled" if body.human_takeover else "Automation resumed for conversation"
        ),
        category=ActivityCategory.inbox,
        brand_id=conv.brand_id,
        admin_id=admin.id,
    )
    return ConversationOut.model_validate(conv)


@router.post("/conversations/{conversation_id}/process-ai")
async def process_ai(
    conversation_id: UUID,
    db: DbSession,
    admin: CurrentAdmin,
    body: ProcessAIRequest | None = None,
) -> dict[str, Any]:
    """Manually run the AI automation pipeline for a conversation (demo + real brands)."""
    result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = result.scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    force = True if body is None else body.force
    outcome = await process_conversation(db, str(conversation_id), force=force)
    await log_activity(
        db,
        action="manual_ai_process",
        message=f"Manual AI process → {outcome.get('status')}",
        category=ActivityCategory.automation,
        brand_id=conv.brand_id,
        admin_id=admin.id,
        meta={"conversation_id": str(conversation_id), "outcome": outcome},
    )
    return outcome
