from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class BrandAutomationOut(BaseModel):
    id: UUID
    brand_id: UUID
    automation_enabled: bool
    reply_to_dms: bool
    reply_to_comments: bool
    moderate_comments: bool
    keyword_comment_to_dm: bool
    comment_keywords: list[Any]
    spam_keywords: list[Any]
    holding_message: str
    grouping_window_seconds: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class BrandAutomationUpdate(BaseModel):
    automation_enabled: Optional[bool] = None
    reply_to_dms: Optional[bool] = None
    reply_to_comments: Optional[bool] = None
    moderate_comments: Optional[bool] = None
    keyword_comment_to_dm: Optional[bool] = None
    comment_keywords: Optional[list[str]] = None
    spam_keywords: Optional[list[str]] = None
    holding_message: Optional[str] = Field(default=None, max_length=2000)
    grouping_window_seconds: Optional[int] = Field(default=None, ge=5, le=300)


class GlobalSettingsOut(BaseModel):
    global_automation_enabled: bool
    emergency_shutdown: bool
    emergency_shutdown_reason: Optional[str]
    emergency_shutdown_at: Optional[datetime]
    extras: dict[str, Any]

    model_config = {"from_attributes": True}


class EmergencyShutdownRequest(BaseModel):
    enabled: bool
    reason: str = ""
