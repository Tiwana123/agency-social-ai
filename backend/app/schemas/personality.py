from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class PersonalityUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    tone: str | None = None
    voice_guidelines: str | None = None
    do_list: str | None = None
    dont_list: str | None = None
    language: str | None = None
    system_prompt_extra: str | None = None
    emoji_policy: str | None = None


class PersonalityOut(BaseModel):
    id: UUID
    brand_id: UUID
    display_name: str
    tone: str
    voice_guidelines: str
    do_list: str
    dont_list: str
    language: str
    system_prompt_extra: str
    emoji_policy: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
