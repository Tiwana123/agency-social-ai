from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.db.brand_scope import get_brand_or_404
from app.db.models import AIPersonality, ActivityCategory
from app.schemas.personality import PersonalityOut, PersonalityUpdate
from app.services.activity import log_activity

router = APIRouter(prefix="/brands/{brand_id}/personality")


@router.get("", response_model=PersonalityOut)
async def get_personality(brand_id: UUID, db: DbSession, _: CurrentAdmin) -> PersonalityOut:
    await get_brand_or_404(db, brand_id)
    result = await db.execute(select(AIPersonality).where(AIPersonality.brand_id == brand_id))
    personality = result.scalar_one_or_none()
    if personality is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personality not found")
    return PersonalityOut.model_validate(personality)


@router.put("", response_model=PersonalityOut)
async def update_personality(
    brand_id: UUID, body: PersonalityUpdate, db: DbSession, admin: CurrentAdmin
) -> PersonalityOut:
    await get_brand_or_404(db, brand_id)
    result = await db.execute(select(AIPersonality).where(AIPersonality.brand_id == brand_id))
    personality = result.scalar_one_or_none()
    if personality is None:
        personality = AIPersonality(brand_id=brand_id)
        db.add(personality)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(personality, key, value)
    await db.flush()
    await log_activity(
        db,
        action="personality_updated",
        message="AI personality updated",
        category=ActivityCategory.brand,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return PersonalityOut.model_validate(personality)
