from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.db.models import ActivityLog
from app.schemas.common import Paginated
from pydantic import BaseModel
from datetime import datetime
from typing import Any, Optional


class ActivityOut(BaseModel):
    id: UUID
    brand_id: Optional[UUID]
    admin_id: Optional[UUID]
    category: str
    action: str
    message: str
    meta: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


router = APIRouter(prefix="/activity")


@router.get("", response_model=Paginated[ActivityOut])
async def list_activity(
    db: DbSession,
    _: CurrentAdmin,
    brand_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> Paginated[ActivityOut]:
    q = select(ActivityLog)
    if brand_id:
        q = q.where(ActivityLog.brand_id == brand_id)
    q = q.order_by(ActivityLog.created_at.desc()).limit(limit).offset(offset)
    items = list((await db.execute(q)).scalars().all())
    count_q = select(ActivityLog)
    if brand_id:
        count_q = count_q.where(ActivityLog.brand_id == brand_id)
    total = len((await db.execute(count_q)).scalars().all())
    return Paginated(
        items=[
            ActivityOut(
                id=i.id,
                brand_id=i.brand_id,
                admin_id=i.admin_id,
                category=i.category.value,
                action=i.action,
                message=i.message,
                meta=i.meta or {},
                created_at=i.created_at,
            )
            for i in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
