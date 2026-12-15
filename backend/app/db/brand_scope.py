"""Brand isolation helpers — every brand-owned query must go through these."""

from __future__ import annotations

import uuid
from typing import TypeVar

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from app.db.models import Brand

T = TypeVar("T", bound=DeclarativeBase)


async def get_brand_or_404(db: AsyncSession, brand_id: uuid.UUID) -> Brand:
    result = await db.execute(select(Brand).where(Brand.id == brand_id))
    brand = result.scalar_one_or_none()
    if brand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand not found")
    return brand


def require_brand_id(model: type[T], brand_id: uuid.UUID) -> Select[tuple[T]]:
    """Build a select that is always filtered by brand_id."""
    if not hasattr(model, "brand_id"):
        raise TypeError(f"{model.__name__} is not brand-scoped")
    return select(model).where(model.brand_id == brand_id)  # type: ignore[attr-defined]


async def get_brand_owned_or_404(
    db: AsyncSession,
    model: type[T],
    brand_id: uuid.UUID,
    entity_id: uuid.UUID,
) -> T:
    if not hasattr(model, "brand_id") or not hasattr(model, "id"):
        raise TypeError(f"{model.__name__} is not brand-scoped with id")
    result = await db.execute(
        select(model).where(
            model.id == entity_id,  # type: ignore[attr-defined]
            model.brand_id == brand_id,  # type: ignore[attr-defined]
        )
    )
    entity = result.scalar_one_or_none()
    if entity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{model.__name__} not found for this brand",
        )
    return entity


def assert_same_brand(entity_brand_id: uuid.UUID, brand_id: uuid.UUID) -> None:
    if entity_brand_id != brand_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-brand access denied",
        )
