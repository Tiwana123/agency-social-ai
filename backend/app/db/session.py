from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=settings.app_debug and settings.app_env == "development",
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    from app.db import models  # noqa: F401
    from app.db.base import Base

    async with engine.begin() as conn:
        # Enable pgvector extension when available
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.run_sync(Base.metadata.create_all)
        # Lightweight additive migration for existing DBs
        await conn.exec_driver_sql(
            "ALTER TABLE brands ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_brands_is_demo ON brands (is_demo)"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE ai_personalities ALTER COLUMN emoji_policy TYPE VARCHAR(255)"
        )
