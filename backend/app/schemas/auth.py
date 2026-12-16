from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return str(v).lower().strip()


class AdminOut(BaseModel):
    id: UUID
    email: EmailStr
    display_name: str
    is_active: bool
    mfa_enabled: bool = False

    model_config = {"from_attributes": True}


class SessionOut(BaseModel):
    admin: AdminOut
    expires_at: datetime
    mfa_required: bool = False
    mfa_enabled: bool = False
    message: str | None = None
