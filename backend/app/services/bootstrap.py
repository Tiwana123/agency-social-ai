from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import ActivityCategory, Admin, GlobalSettings
from app.services.activity import log_activity
from app.services.demo_seed import ensure_demo_data
from app.services.derien_seed import ensure_derien_poc


async def ensure_bootstrap(db: AsyncSession) -> None:
    settings = get_settings()

    count = await db.scalar(select(func.count()).select_from(Admin))
    if not count:
        admin = Admin(
            email=settings.admin_email.lower().strip(),
            password_hash=hash_password(settings.admin_password),
            display_name="Agency Admin",
        )
        db.add(admin)
        await db.flush()
        await log_activity(
            db,
            action="admin_bootstrapped",
            message=f"Initial admin created: {admin.email}",
            category=ActivityCategory.auth,
            admin_id=admin.id,
        )

    global_row = await db.get(GlobalSettings, 1)
    if global_row is None:
        db.add(
            GlobalSettings(
                id=1,
                global_automation_enabled=settings.global_automation_enabled,
                emergency_shutdown=False,
            )
        )
        await db.flush()

    # Demo / POC seeds never run automatically in production.
    if settings.is_production:
        return

    # Fictional demo brands for testing without Meta/AI credentials.
    if settings.seed_demo_data:
        await ensure_demo_data(db)

    # Primary real-brand POC (De Rien) — scalable multi-brand architecture unchanged.
    if settings.seed_derien_poc:
        await ensure_derien_poc(db)
