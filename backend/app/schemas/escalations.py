from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.models import EscalationStatus


class EscalationOut(BaseModel):
    id: UUID
    brand_id: UUID
    conversation_id: Optional[UUID]
    status: EscalationStatus
    reason: str
    priority: str
    email_notified: bool
    resolved_at: Optional[datetime]
    resolution_notes: Optional[str]
    meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EscalationResolve(BaseModel):
    resolution_notes: str = Field(default="", max_length=5000)
    status: EscalationStatus = EscalationStatus.resolved
