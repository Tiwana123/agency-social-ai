from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ActivityCategory, ActivityLog


async def log_activity(
    db: AsyncSession,
    *,
    action: str,
    message: str,
    category: ActivityCategory = ActivityCategory.system,
    brand_id: Optional[uuid.UUID] = None,
    admin_id: Optional[uuid.UUID] = None,
    meta: Optional[dict[str, Any]] = None,
) -> ActivityLog:
    entry = ActivityLog(
        brand_id=brand_id,
        admin_id=admin_id,
        category=category,
        action=action,
        message=message,
        meta=meta or {},
    )
    db.add(entry)
    await db.flush()
    return entry
