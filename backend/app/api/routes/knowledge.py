from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.core.config import get_settings
from app.db.brand_scope import get_brand_or_404, get_brand_owned_or_404
from app.db.models import ActivityCategory, KnowledgeApproval, KnowledgeItem, KnowledgeType
from app.schemas.common import MessageResponse, Paginated
from app.schemas.knowledge import KnowledgeCreate, KnowledgeOut, KnowledgeUpdate
from app.services.activity import log_activity
from app.services.knowledge import extract_url_content, save_upload, flag_conflicts

router = APIRouter(prefix="/brands/{brand_id}/knowledge")
settings = get_settings()


@router.get("", response_model=Paginated[KnowledgeOut])
async def list_knowledge(
    brand_id: UUID,
    db: DbSession,
    _: CurrentAdmin,
    approval_status: KnowledgeApproval | None = None,
    knowledge_type: KnowledgeType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Paginated[KnowledgeOut]:
    await get_brand_or_404(db, brand_id)
    q = select(KnowledgeItem).where(KnowledgeItem.brand_id == brand_id)
    if approval_status:
        q = q.where(KnowledgeItem.approval_status == approval_status)
    if knowledge_type:
        q = q.where(KnowledgeItem.knowledge_type == knowledge_type)
    q = q.order_by(KnowledgeItem.updated_at.desc()).limit(limit).offset(offset)
    result = await db.execute(q)
    items = list(result.scalars().all())
    # Count via filtered query without limit — good enough for agency scale
    count_q = select(KnowledgeItem).where(KnowledgeItem.brand_id == brand_id)
    if approval_status:
        count_q = count_q.where(KnowledgeItem.approval_status == approval_status)
    if knowledge_type:
        count_q = count_q.where(KnowledgeItem.knowledge_type == knowledge_type)
    all_items = (await db.execute(count_q)).scalars().all()
    return Paginated(
        items=[KnowledgeOut.model_validate(i) for i in items],
        total=len(all_items),
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=KnowledgeOut, status_code=status.HTTP_201_CREATED)
async def create_knowledge(
    brand_id: UUID, body: KnowledgeCreate, db: DbSession, admin: CurrentAdmin
) -> KnowledgeOut:
    await get_brand_or_404(db, brand_id)
    item = KnowledgeItem(brand_id=brand_id, **body.model_dump())
    db.add(item)
    await db.flush()
    await flag_conflicts(db, brand_id, item)
    await log_activity(
        db,
        action="knowledge_created",
        message=f"Knowledge item '{item.title}' created",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return KnowledgeOut.model_validate(item)


@router.post("/from-url", response_model=KnowledgeOut, status_code=status.HTTP_201_CREATED)
async def create_from_url(
    brand_id: UUID,
    db: DbSession,
    admin: CurrentAdmin,
    url: str = Form(...),
    title: str | None = Form(None),
    refresh_daily: bool = Form(False),
) -> KnowledgeOut:
    await get_brand_or_404(db, brand_id)
    content, resolved_title = await extract_url_content(url)
    item = KnowledgeItem(
        brand_id=brand_id,
        title=title or resolved_title or url,
        content=content,
        knowledge_type=KnowledgeType.url,
        approval_status=KnowledgeApproval.unapproved,
        source_url=url,
        refresh_daily=refresh_daily,
    )
    db.add(item)
    await db.flush()
    await flag_conflicts(db, brand_id, item)
    await log_activity(
        db,
        action="knowledge_from_url",
        message=f"Imported knowledge from URL: {url}",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return KnowledgeOut.model_validate(item)


@router.post("/upload", response_model=KnowledgeOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    brand_id: UUID,
    db: DbSession,
    admin: CurrentAdmin,
    file: UploadFile = File(...),
    title: str | None = Form(None),
) -> KnowledgeOut:
    await get_brand_or_404(db, brand_id)
    path, text = await save_upload(brand_id, file)
    item = KnowledgeItem(
        brand_id=brand_id,
        title=title or file.filename or "Uploaded document",
        content=text,
        knowledge_type=KnowledgeType.document,
        approval_status=KnowledgeApproval.unapproved,
        file_path=path,
    )
    db.add(item)
    await db.flush()
    await flag_conflicts(db, brand_id, item)
    await log_activity(
        db,
        action="knowledge_uploaded",
        message=f"Uploaded document '{item.title}'",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return KnowledgeOut.model_validate(item)


@router.get("/{item_id}", response_model=KnowledgeOut)
async def get_knowledge(
    brand_id: UUID, item_id: UUID, db: DbSession, _: CurrentAdmin
) -> KnowledgeOut:
    item = await get_brand_owned_or_404(db, KnowledgeItem, brand_id, item_id)
    return KnowledgeOut.model_validate(item)


@router.patch("/{item_id}", response_model=KnowledgeOut)
async def update_knowledge(
    brand_id: UUID,
    item_id: UUID,
    body: KnowledgeUpdate,
    db: DbSession,
    admin: CurrentAdmin,
) -> KnowledgeOut:
    item = await get_brand_owned_or_404(db, KnowledgeItem, brand_id, item_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    await db.flush()
    await flag_conflicts(db, brand_id, item)
    await log_activity(
        db,
        action="knowledge_updated",
        message=f"Knowledge item '{item.title}' updated",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return KnowledgeOut.model_validate(item)


@router.post("/{item_id}/approve", response_model=KnowledgeOut)
async def approve_knowledge(
    brand_id: UUID, item_id: UUID, db: DbSession, admin: CurrentAdmin
) -> KnowledgeOut:
    item = await get_brand_owned_or_404(db, KnowledgeItem, brand_id, item_id)
    item.approval_status = KnowledgeApproval.approved
    await db.flush()
    await log_activity(
        db,
        action="knowledge_approved",
        message=f"Knowledge item '{item.title}' approved",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return KnowledgeOut.model_validate(item)


@router.delete("/{item_id}", response_model=MessageResponse)
async def delete_knowledge(
    brand_id: UUID, item_id: UUID, db: DbSession, admin: CurrentAdmin
) -> MessageResponse:
    item = await get_brand_owned_or_404(db, KnowledgeItem, brand_id, item_id)
    title = item.title
    await db.delete(item)
    await log_activity(
        db,
        action="knowledge_deleted",
        message=f"Knowledge item '{title}' deleted",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
    )
    return MessageResponse(message="Knowledge item deleted")
