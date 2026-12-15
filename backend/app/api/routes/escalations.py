from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.db.brand_scope import get_brand_or_404
from app.db.models import ActivityCategory, Escalation, EscalationStatus
from app.schemas.common import Paginated
from app.schemas.escalations import EscalationOut, EscalationResolve
from app.services.activity import log_activity

router = APIRouter(prefix="/escalations")


@router.get("", response_model=Paginated[EscalationOut])
async def list_escalations(
    db: DbSession,
    _: CurrentAdmin,
    brand_id: UUID | None = None,
    status_filter: EscalationStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Paginated[EscalationOut]:
    q = select(Escalation)
    if brand_id:
        await get_brand_or_404(db, brand_id)
        q = q.where(Escalation.brand_id == brand_id)
    if status_filter:
        q = q.where(Escalation.status == status_filter)
    q = q.order_by(Escalation.created_at.desc()).limit(limit).offset(offset)
    items = list((await db.execute(q)).scalars().all())
    count_q = select(Escalation)
    if brand_id:
        count_q = count_q.where(Escalation.brand_id == brand_id)
    if status_filter:
        count_q = count_q.where(Escalation.status == status_filter)
    total = len((await db.execute(count_q)).scalars().all())
    return Paginated(
        items=[EscalationOut.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/{escalation_id}/resolve", response_model=EscalationOut)
async def resolve_escalation(
    escalation_id: UUID, body: EscalationResolve, db: DbSession, admin: CurrentAdmin
) -> EscalationOut:
    result = await db.execute(select(Escalation).where(Escalation.id == escalation_id))
    esc = result.scalar_one_or_none()
    if esc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Escalation not found")
    esc.status = body.status
    esc.resolution_notes = body.resolution_notes
    if body.status in (EscalationStatus.resolved, EscalationStatus.dismissed):
        esc.resolved_at = datetime.now(timezone.utc)
    await db.flush()
    await log_activity(
        db,
        action="escalation_resolved",
        message=f"Escalation marked {body.status.value}",
        category=ActivityCategory.escalation,
        brand_id=esc.brand_id,
        admin_id=admin.id,
    )
    return EscalationOut.model_validate(esc)
