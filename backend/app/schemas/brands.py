from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.db.models import BrandStatus


class BrandCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = None
    website_url: Optional[str] = None
    timezone: str = "UTC"

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return v.strip().lower().replace(" ", "-")


class BrandUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    website_url: Optional[str] = None
    timezone: Optional[str] = None
    logo_url: Optional[str] = None
    status: Optional[BrandStatus] = None
    settings: Optional[dict[str, Any]] = None


class BrandOut(BaseModel):
    id: UUID
    name: str
    slug: str
    status: BrandStatus
    description: Optional[str]
    logo_url: Optional[str]
    website_url: Optional[str]
    timezone: str
    settings: dict[str, Any]
    setup_complete: bool
    is_demo: bool = False
    created_at: datetime
    updated_at: datetime
    social_account_count: int = 0
    automation_enabled: Optional[bool] = None

    model_config = {"from_attributes": True}


class BrandListOut(BaseModel):
    items: list[BrandOut]
    total: int
