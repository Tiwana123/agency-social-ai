from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.db.brand_scope import get_brand_or_404
from app.db.models import ActivityCategory, BrandAutomationSettings, GlobalSettings
from app.schemas.automation import (
    BrandAutomationOut,
    BrandAutomationUpdate,
    EmergencyShutdownRequest,
    GlobalSettingsOut,
)
from app.services.activity import log_activity

router = APIRouter()


@router.get("/brands/{brand_id}/automation", response_model=BrandAutomationOut)
async def get_brand_automation(
    brand_id: UUID, db: DbSession, _: CurrentAdmin
) -> BrandAutomationOut:
    await get_brand_or_404(db, brand_id)
    result = await db.execute(
        select(BrandAutomationSettings).where(BrandAutomationSettings.brand_id == brand_id)
    )
    settings_row = result.scalar_one_or_none()
    if settings_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Automation settings missing")
    return BrandAutomationOut.model_validate(settings_row)


@router.put("/brands/{brand_id}/automation", response_model=BrandAutomationOut)
async def update_brand_automation(
    brand_id: UUID, body: BrandAutomationUpdate, db: DbSession, admin: CurrentAdmin
) -> BrandAutomationOut:
    await get_brand_or_404(db, brand_id)
    result = await db.execute(
        select(BrandAutomationSettings).where(BrandAutomationSettings.brand_id == brand_id)
    )
    settings_row = result.scalar_one_or_none()
    if settings_row is None:
        settings_row = BrandAutomationSettings(brand_id=brand_id)
        db.add(settings_row)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(settings_row, key, value)
    await db.flush()
    await log_activity(
        db,
        action="automation_updated",
        message="Brand automation settings updated",
        category=ActivityCategory.automation,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return BrandAutomationOut.model_validate(settings_row)


@router.get("/settings/global", response_model=GlobalSettingsOut)
async def get_global_settings(db: DbSession, _: CurrentAdmin) -> GlobalSettingsOut:
    row = await db.get(GlobalSettings, 1)
    if row is None:
        row = GlobalSettings(id=1)
        db.add(row)
        await db.flush()
    return GlobalSettingsOut.model_validate(row)


@router.post("/settings/emergency-shutdown", response_model=GlobalSettingsOut)
async def emergency_shutdown(
    body: EmergencyShutdownRequest, db: DbSession, admin: CurrentAdmin
) -> GlobalSettingsOut:
    row = await db.get(GlobalSettings, 1)
    if row is None:
        row = GlobalSettings(id=1)
        db.add(row)
    row.emergency_shutdown = body.enabled
    row.global_automation_enabled = not body.enabled
    row.emergency_shutdown_reason = body.reason if body.enabled else None
    row.emergency_shutdown_at = datetime.now(timezone.utc) if body.enabled else None
    await db.flush()
    await log_activity(
        db,
        action="emergency_shutdown" if body.enabled else "emergency_shutdown_cleared",
        message=(
            f"GLOBAL emergency automation shutdown ENABLED: {body.reason}"
            if body.enabled
            else "Global emergency shutdown cleared"
        ),
        category=ActivityCategory.settings,
        admin_id=admin.id,
    )
    return GlobalSettingsOut.model_validate(row)
