from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.models import (
    KnowledgeApproval,
    KnowledgeSourceKind,
    KnowledgeSourceStatus,
    KnowledgeType,
)


class KnowledgeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = ""
    knowledge_type: KnowledgeType = KnowledgeType.manual
    approval_status: KnowledgeApproval = KnowledgeApproval.unapproved
    source_url: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    refresh_daily: bool = False


class KnowledgeUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    content: Optional[str] = None
    knowledge_type: Optional[KnowledgeType] = None
    approval_status: Optional[KnowledgeApproval] = None
    source_url: Optional[str] = None
    tags: Optional[list[str]] = None
    refresh_daily: Optional[bool] = None
    conflict_flag: Optional[bool] = None
    conflict_notes: Optional[str] = None


class KnowledgeOut(BaseModel):
    id: UUID
    brand_id: UUID
    source_id: Optional[UUID] = None
    title: str
    content: str
    knowledge_type: KnowledgeType
    approval_status: KnowledgeApproval
    source_url: Optional[str]
    file_path: Optional[str]
    tags: list[Any]
    conflict_flag: bool
    conflict_notes: Optional[str]
    refresh_daily: bool
    last_refreshed_at: Optional[datetime]
    meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class KnowledgeSourceCreate(BaseModel):
    url: str = Field(min_length=1, max_length=1000)
    kind: KnowledgeSourceKind = KnowledgeSourceKind.website
    label: str = Field(default="", max_length=200)
    status: KnowledgeSourceStatus | None = None
    refresh_daily: bool = True
    meta: dict[str, Any] = Field(default_factory=dict)


class KnowledgeSourceOut(BaseModel):
    id: UUID
    brand_id: UUID
    kind: KnowledgeSourceKind
    label: str
    url: str
    status: KnowledgeSourceStatus
    refresh_daily: bool
    last_refreshed_at: Optional[datetime]
    last_error: Optional[str]
    meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
