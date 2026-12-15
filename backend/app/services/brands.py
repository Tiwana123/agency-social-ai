from __future__ import annotations

import re
import uuid
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    AIPersonality,
    ActivityCategory,
    Brand,
    BrandAutomationSettings,
    BrandStatus,
    SocialAccount,
)
from app.schemas.brands import BrandCreate, BrandOut, BrandUpdate
from app.services.activity import log_activity


def slugify(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s or "brand"


async def unique_slug(db: AsyncSession, base: str, exclude_id: Optional[uuid.UUID] = None) -> str:
    candidate = base
    n = 2
    while True:
        q = select(Brand).where(Brand.slug == candidate)
        if exclude_id:
            q = q.where(Brand.id != exclude_id)
        existing = await db.scalar(q)
        if not existing:
            return candidate
        candidate = f"{base}-{n}"
        n += 1


def brand_to_out(brand: Brand) -> BrandOut:
    accounts = brand.social_accounts or []
    automation = brand.automation
    return BrandOut(
        id=brand.id,
        name=brand.name,
        slug=brand.slug,
        status=brand.status,
        description=brand.description,
        logo_url=brand.logo_url,
        website_url=brand.website_url,
        timezone=brand.timezone,
        settings=brand.settings or {},
        setup_complete=brand.setup_complete,
        is_demo=bool(brand.is_demo),
        created_at=brand.created_at,
        updated_at=brand.updated_at,
        social_account_count=len(accounts),
        automation_enabled=automation.automation_enabled if automation else None,
    )


async def create_brand(
    db: AsyncSession,
    data: BrandCreate,
    admin_id: uuid.UUID,
) -> Brand:
    base_slug = data.slug or slugify(data.name)
    slug = await unique_slug(db, base_slug)
    brand = Brand(
        name=data.name.strip(),
        slug=slug,
        status=BrandStatus.draft,
        description=data.description,
        website_url=data.website_url,
        timezone=data.timezone or "UTC",
        setup_complete=False,
        is_demo=False,  # API-created brands are always real client brands
    )
    db.add(brand)
    await db.flush()

    db.add(
        AIPersonality(
            brand_id=brand.id,
            display_name=f"{brand.name} Assistant",
            tone="friendly professional",
            voice_guidelines="Be helpful, accurate, and on-brand. Never invent policies or prices.",
        )
    )
    db.add(BrandAutomationSettings(brand_id=brand.id))
    await db.flush()

    await log_activity(
        db,
        action="brand_created",
        message=f"Brand '{brand.name}' created",
        category=ActivityCategory.brand,
        brand_id=brand.id,
        admin_id=admin_id,
    )
    return brand


async def list_brands(db: AsyncSession) -> list[Brand]:
    result = await db.execute(
        select(Brand)
        .options(selectinload(Brand.social_accounts), selectinload(Brand.automation))
        .order_by(Brand.name)
    )
    return list(result.scalars().all())


async def get_brand(db: AsyncSession, brand_id: uuid.UUID) -> Brand:
    result = await db.execute(
        select(Brand)
        .where(Brand.id == brand_id)
        .options(
            selectinload(Brand.social_accounts),
            selectinload(Brand.automation),
            selectinload(Brand.personality),
        )
    )
    brand = result.scalar_one_or_none()
    if brand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand not found")
    return brand


async def update_brand(
    db: AsyncSession,
    brand_id: uuid.UUID,
    data: BrandUpdate,
    admin_id: uuid.UUID,
) -> Brand:
    brand = await get_brand(db, brand_id)
    payload = data.model_dump(exclude_unset=True)
    for key, value in payload.items():
        setattr(brand, key, value)
    await db.flush()
    await log_activity(
        db,
        action="brand_updated",
        message=f"Brand '{brand.name}' updated",
        category=ActivityCategory.brand,
        brand_id=brand.id,
        admin_id=admin_id,
        meta={"fields": list(payload.keys())},
    )
    return brand


async def set_brand_status(
    db: AsyncSession,
    brand_id: uuid.UUID,
    status_value: BrandStatus,
    admin_id: uuid.UUID,
) -> Brand:
    brand = await get_brand(db, brand_id)
    brand.status = status_value
    if status_value == BrandStatus.paused and brand.automation:
        brand.automation.automation_enabled = False
    await db.flush()
    await log_activity(
        db,
        action="brand_status_changed",
        message=f"Brand '{brand.name}' status → {status_value.value}",
        category=ActivityCategory.brand,
        brand_id=brand.id,
        admin_id=admin_id,
    )
    return brand


async def delete_brand(db: AsyncSession, brand_id: uuid.UUID, admin_id: uuid.UUID) -> None:
    brand = await get_brand(db, brand_id)
    name = brand.name
    await db.delete(brand)
    await log_activity(
        db,
        action="brand_deleted",
        message=f"Brand '{name}' deleted",
        category=ActivityCategory.brand,
        admin_id=admin_id,
        meta={"brand_id": str(brand_id)},
    )


async def brand_counts(db: AsyncSession) -> dict[str, int]:
    total = await db.scalar(select(func.count()).select_from(Brand)) or 0
    active = await db.scalar(
        select(func.count()).select_from(Brand).where(Brand.status == BrandStatus.active)
    ) or 0
    paused = await db.scalar(
        select(func.count()).select_from(Brand).where(Brand.status == BrandStatus.paused)
    ) or 0
    draft = await db.scalar(
        select(func.count()).select_from(Brand).where(Brand.status.in_([BrandStatus.draft, BrandStatus.incomplete]))
    ) or 0
    accounts = await db.scalar(select(func.count()).select_from(SocialAccount)) or 0
    return {
        "brands_total": total,
        "brands_active": active,
        "brands_paused": paused,
        "brands_draft": draft,
        "social_accounts": accounts,
    }
