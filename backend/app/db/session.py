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
        # Knowledge sources (create_all adds new table; ensure FK column on existing DBs)
        await conn.exec_driver_sql(
            """
            DO $$ BEGIN
              CREATE TYPE knowledge_source_kind AS ENUM ('website', 'instagram', 'other');
            EXCEPTION WHEN duplicate_object THEN NULL;
            END $$
            """
        )
        await conn.exec_driver_sql(
            """
            DO $$ BEGIN
              CREATE TYPE knowledge_source_status AS ENUM ('active', 'awaiting_meta', 'disabled');
            EXCEPTION WHEN duplicate_object THEN NULL;
            END $$
            """
        )
        await conn.exec_driver_sql(
            """
            CREATE TABLE IF NOT EXISTS brand_knowledge_sources (
              id UUID PRIMARY KEY,
              brand_id UUID NOT NULL REFERENCES brands(id) ON DELETE CASCADE,
              kind knowledge_source_kind NOT NULL DEFAULT 'website',
              label VARCHAR(200) NOT NULL DEFAULT '',
              url VARCHAR(1000) NOT NULL,
              status knowledge_source_status NOT NULL DEFAULT 'active',
              refresh_daily BOOLEAN NOT NULL DEFAULT TRUE,
              last_refreshed_at TIMESTAMPTZ NULL,
              last_error TEXT NULL,
              meta JSONB NOT NULL DEFAULT '{}'::jsonb,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              CONSTRAINT uq_brand_knowledge_source_url UNIQUE (brand_id, url)
            )
            """
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_knowledge_sources_brand ON brand_knowledge_sources (brand_id)"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_brand_knowledge_sources_brand_id ON brand_knowledge_sources (brand_id)"
        )
        await conn.exec_driver_sql(
            """
            ALTER TABLE knowledge_items
              ADD COLUMN IF NOT EXISTS source_id UUID NULL
              REFERENCES brand_knowledge_sources(id) ON DELETE SET NULL
            """
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_knowledge_items_source_id ON knowledge_items (source_id)"
        )
        # MFA columns on admins
        await conn.exec_driver_sql(
            "ALTER TABLE admins ADD COLUMN IF NOT EXISTS mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE admins ADD COLUMN IF NOT EXISTS mfa_secret_encrypted TEXT NULL"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE admins ADD COLUMN IF NOT EXISTS mfa_confirmed_at TIMESTAMPTZ NULL"
        )
        # Global uniqueness: one Meta Page / IG account per platform across brands.
        # Dedupe safely — keep the oldest row per (platform, external_id).
        await conn.exec_driver_sql(
            """
            DELETE FROM social_accounts a
            USING social_accounts b
            WHERE a.platform = b.platform
              AND a.external_id = b.external_id
              AND a.created_at > b.created_at
            """
        )
        await conn.exec_driver_sql(
            """
            DO $$ BEGIN
              IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_platform_external_global'
              ) THEN
                ALTER TABLE social_accounts
                  ADD CONSTRAINT uq_platform_external_global UNIQUE (platform, external_id);
              END IF;
            END $$
            """
        )
