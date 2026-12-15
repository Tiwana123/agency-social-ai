from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.core.config import get_settings
from app.db.brand_scope import get_brand_or_404, get_brand_owned_or_404
from app.db.models import (
    ActivityCategory,
    BrandKnowledgeSource,
    KnowledgeApproval,
    KnowledgeItem,
    KnowledgeSourceKind,
    KnowledgeSourceStatus,
    KnowledgeType,
)
from app.schemas.common import MessageResponse, Paginated
from app.schemas.knowledge import (
    KnowledgeCreate,
    KnowledgeOut,
    KnowledgeSourceCreate,
    KnowledgeSourceOut,
    KnowledgeUpdate,
)
from app.services.activity import log_activity
from app.services.knowledge import flag_conflicts, save_upload
from app.services.knowledge_sources import (
    import_url_as_knowledge,
    refresh_knowledge_item_from_url,
    sync_website_source,
    upsert_source,
)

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


@router.get("/sources", response_model=list[KnowledgeSourceOut])
async def list_sources(brand_id: UUID, db: DbSession, _: CurrentAdmin) -> list[KnowledgeSourceOut]:
    await get_brand_or_404(db, brand_id)
    result = await db.execute(
        select(BrandKnowledgeSource)
        .where(BrandKnowledgeSource.brand_id == brand_id)
        .order_by(BrandKnowledgeSource.created_at.asc())
    )
    return [KnowledgeSourceOut.model_validate(s) for s in result.scalars().all()]


@router.post("/sources", response_model=KnowledgeSourceOut, status_code=status.HTTP_201_CREATED)
async def create_source(
    brand_id: UUID,
    body: KnowledgeSourceCreate,
    db: DbSession,
    admin: CurrentAdmin,
) -> KnowledgeSourceOut:
    await get_brand_or_404(db, brand_id)
    status_value = body.status
    if status_value is None:
        if body.kind == KnowledgeSourceKind.instagram:
            status_value = KnowledgeSourceStatus.awaiting_meta
        else:
            status_value = KnowledgeSourceStatus.active
    source = await upsert_source(
        db,
        brand_id=brand_id,
        url=body.url,
        kind=body.kind,
        label=body.label or body.url,
        status=status_value,
        refresh_daily=body.refresh_daily,
        meta=body.meta,
    )
    await log_activity(
        db,
        action="knowledge_source_registered",
        message=f"Registered knowledge source ({source.kind.value}): {source.url}",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
        meta={"source_id": str(source.id), "status": source.status.value},
    )
    return KnowledgeSourceOut.model_validate(source)


@router.post("/sources/{source_id}/sync")
async def sync_source(
    brand_id: UUID,
    source_id: UUID,
    db: DbSession,
    admin: CurrentAdmin,
) -> dict:
    """Manually refresh a registered source. Website extracts pages; Instagram stays awaiting Meta."""
    await get_brand_or_404(db, brand_id)
    source = await get_brand_owned_or_404(db, BrandKnowledgeSource, brand_id, source_id)
    if source.kind == KnowledgeSourceKind.instagram or source.status == KnowledgeSourceStatus.awaiting_meta:
        return {
            "status": "awaiting_meta",
            "source_id": str(source.id),
            "kind": source.kind.value,
            "message": (
                "Instagram is registered as a brand knowledge source but extraction is not active. "
                "Official Meta integration is required before Instagram content can be imported."
            ),
        }
    result = await sync_website_source(db, source)
    await log_activity(
        db,
        action="knowledge_source_synced",
        message=f"Synced knowledge source {source.url}",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
        meta=result,
    )
    return result


@router.post("/refresh-daily")
async def refresh_daily_now(brand_id: UUID, db: DbSession, admin: CurrentAdmin) -> dict:
    """Manual trigger: refresh all daily URL items + active website sources for this brand.

    Changed content is moved to proposed/unapproved until re-approved. AI only uses approved.
    """
    await get_brand_or_404(db, brand_id)
    sources = (
        await db.execute(
            select(BrandKnowledgeSource).where(
                BrandKnowledgeSource.brand_id == brand_id,
                BrandKnowledgeSource.refresh_daily.is_(True),
                BrandKnowledgeSource.status == KnowledgeSourceStatus.active,
                BrandKnowledgeSource.kind == KnowledgeSourceKind.website,
            )
        )
    ).scalars().all()

    source_results = []
    for source in sources:
        source_results.append(await sync_website_source(db, source))

    items = (
        await db.execute(
            select(KnowledgeItem).where(
                KnowledgeItem.brand_id == brand_id,
                KnowledgeItem.refresh_daily.is_(True),
                KnowledgeItem.source_url.is_not(None),
            )
        )
    ).scalars().all()
    # Items already covered by a source sync still go through item refresh (idempotent hash check)
    item_results = []
    for item in items:
        item_results.append(await refresh_knowledge_item_from_url(db, item))

    await log_activity(
        db,
        action="knowledge_manual_daily_refresh",
        message="Manual daily knowledge refresh triggered",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
        meta={
            "sources": len(source_results),
            "items": len(item_results),
        },
    )
    return {
        "status": "ok",
        "sources": source_results,
        "items": item_results,
        "note": "Changed or new items remain unapproved/proposed until explicitly approved.",
    }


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
    item, _action = await import_url_as_knowledge(
        db,
        brand_id=brand_id,
        url=url,
        source=None,
        refresh_daily=refresh_daily,
        title=title,
    )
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
    if isinstance(item.meta, dict) and item.meta.get("pending_reason"):
        meta = dict(item.meta)
        meta.pop("pending_reason", None)
        meta.pop("previous", None)
        item.meta = meta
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


@router.post("/{item_id}/refresh")
async def refresh_item(
    brand_id: UUID, item_id: UUID, db: DbSession, admin: CurrentAdmin
) -> dict:
    item = await get_brand_owned_or_404(db, KnowledgeItem, brand_id, item_id)
    if not item.source_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Knowledge item has no source_url to refresh",
        )
    result = await refresh_knowledge_item_from_url(db, item)
    await log_activity(
        db,
        action="knowledge_item_refreshed",
        message=f"Refreshed knowledge item '{item.title}' from URL",
        category=ActivityCategory.knowledge,
        brand_id=brand_id,
        admin_id=admin.id,
        meta=result,
    )
    return {
        **result,
        "title": item.title,
        "note": "If content changed, status is proposed/unapproved until you approve again.",
    }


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
