from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import CurrentAdmin, DbSession
from app.db.models import BrandStatus
from app.schemas.brands import BrandCreate, BrandListOut, BrandOut, BrandUpdate
from app.schemas.common import MessageResponse
from app.services import brands as brand_service

router = APIRouter(prefix="/brands")


@router.get("", response_model=BrandListOut)
async def list_brands(db: DbSession, _: CurrentAdmin) -> BrandListOut:
    items = await brand_service.list_brands(db)
    outs = [brand_service.brand_to_out(b) for b in items]
    return BrandListOut(items=outs, total=len(outs))


@router.post("", response_model=BrandOut, status_code=status.HTTP_201_CREATED)
async def create_brand(body: BrandCreate, db: DbSession, admin: CurrentAdmin) -> BrandOut:
    brand = await brand_service.create_brand(db, body, admin.id)
    brand = await brand_service.get_brand(db, brand.id)
    return brand_service.brand_to_out(brand)


@router.get("/{brand_id}", response_model=BrandOut)
async def get_brand(brand_id: UUID, db: DbSession, _: CurrentAdmin) -> BrandOut:
    brand = await brand_service.get_brand(db, brand_id)
    return brand_service.brand_to_out(brand)


@router.patch("/{brand_id}", response_model=BrandOut)
async def update_brand(
    brand_id: UUID, body: BrandUpdate, db: DbSession, admin: CurrentAdmin
) -> BrandOut:
    brand = await brand_service.update_brand(db, brand_id, body, admin.id)
    brand = await brand_service.get_brand(db, brand.id)
    return brand_service.brand_to_out(brand)


@router.post("/{brand_id}/pause", response_model=BrandOut)
async def pause_brand(brand_id: UUID, db: DbSession, admin: CurrentAdmin) -> BrandOut:
    brand = await brand_service.set_brand_status(db, brand_id, BrandStatus.paused, admin.id)
    brand = await brand_service.get_brand(db, brand.id)
    return brand_service.brand_to_out(brand)


@router.post("/{brand_id}/resume", response_model=BrandOut)
async def resume_brand(brand_id: UUID, db: DbSession, admin: CurrentAdmin) -> BrandOut:
    brand = await brand_service.set_brand_status(db, brand_id, BrandStatus.active, admin.id)
    if brand.automation:
        brand.automation.automation_enabled = True
    brand = await brand_service.get_brand(db, brand.id)
    return brand_service.brand_to_out(brand)


@router.delete("/{brand_id}", response_model=MessageResponse)
async def delete_brand(brand_id: UUID, db: DbSession, admin: CurrentAdmin) -> MessageResponse:
    await brand_service.delete_brand(db, brand_id, admin.id)
    return MessageResponse(message="Brand deleted")
