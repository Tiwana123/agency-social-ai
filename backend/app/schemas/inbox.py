from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.models import MessageChannel, MessageDirection, MessageSender, SocialPlatform


class ConversationOut(BaseModel):
    id: UUID
    brand_id: UUID
    platform: SocialPlatform
    channel: MessageChannel
    external_thread_id: str
    customer_key: str
    customer_name: Optional[str]
    customer_username: Optional[str]
    is_unread: bool
    is_unanswered: bool
    human_takeover: bool
    automation_paused: bool
    last_message_at: Optional[datetime]
    meta: dict[str, Any]

    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    id: UUID
    brand_id: UUID
    conversation_id: UUID
    external_id: Optional[str]
    direction: MessageDirection
    sender: MessageSender
    channel: MessageChannel
    body: str
    is_hidden_comment: bool
    classification: Optional[str]
    confidence: Optional[float]
    created_at: datetime
    meta: dict[str, Any]

    model_config = {"from_attributes": True}


class ReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class TakeoverRequest(BaseModel):
    human_takeover: bool = True
