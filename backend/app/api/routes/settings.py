from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import CurrentAdmin, DbSession
from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.db.models import ActivityCategory, Admin
from app.schemas.auth import AdminOut
from app.services.activity import log_activity
from fastapi import HTTPException, status
from sqlalchemy import select

router = APIRouter(prefix="/settings")
settings = get_settings()


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=8)
    new_password: str = Field(min_length=10, max_length=128)


class AppConfigOut(BaseModel):
    app_name: str
    app_env: str
    frontend_url: str
    meta_configured: bool
    ai_provider: str
    ai_model: str
    ai_key_configured: bool
    smtp_configured: bool
    escalation_notify_email: EmailStr | str


@router.get("/app-config", response_model=AppConfigOut)
async def app_config(_: CurrentAdmin) -> AppConfigOut:
    return AppConfigOut(
        app_name=settings.app_name,
        app_env=settings.app_env,
        frontend_url=settings.frontend_url,
        meta_configured=bool(settings.meta_app_id and settings.meta_app_secret),
        ai_provider=settings.ai_provider,
        ai_model=settings.ai_model,
        ai_key_configured=bool(settings.ai_api_key),
        smtp_configured=bool(settings.smtp_host),
        escalation_notify_email=settings.escalation_notify_email,
    )


@router.post("/change-password", response_model=AdminOut)
async def change_password(
    body: ChangePasswordRequest, db: DbSession, admin: CurrentAdmin
) -> AdminOut:
    if not verify_password(body.current_password, admin.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password incorrect")
    result = await db.execute(select(Admin).where(Admin.id == admin.id))
    row = result.scalar_one()
    row.password_hash = hash_password(body.new_password)
    await db.flush()
    await log_activity(
        db,
        action="password_changed",
        message="Admin password changed",
        category=ActivityCategory.settings,
        admin_id=admin.id,
    )
    return AdminOut.model_validate(row)
