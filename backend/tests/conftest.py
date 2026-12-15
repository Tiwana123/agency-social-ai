import os

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Force test env before app import
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest"
os.environ["ADMIN_EMAIL"] = "admin@example.com"
os.environ["ADMIN_PASSWORD"] = "test-password-123"
os.environ["TOKEN_ENCRYPTION_KEY"] = ""
os.environ["META_WEBHOOK_VERIFY_TOKEN"] = "test-verify-token"
# Full suite logs in many times; keep auth limiter from flaking tests
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["API_RATE_LIMIT_PER_MINUTE"] = "5000"
# Stay under Groq free-tier ~10 RPM for openai/gpt-oss-20b
os.environ["AI_MAX_REQUESTS_PER_MINUTE"] = "8"

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import Admin, GlobalSettings
from app.db.session import get_db
from app.main import app
from app.services.ai.usage import usage_tracker

get_settings.cache_clear()
usage_tracker.reset()

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://agency:agency@localhost:5432/agency_social_test",
)


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(TEST_DB, echo=False)
    async with eng.begin() as conn:
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest_asyncio.fixture
async def db_session(engine):
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        admin = Admin(
            email="admin@example.com",
            password_hash=hash_password("test-password-123"),
            display_name="Test Admin",
        )
        session.add(admin)
        session.add(GlobalSettings(id=1, global_automation_enabled=True))
        await session.commit()
        yield session


@pytest_asyncio.fixture
async def client(engine, db_session):
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def auth_client(client: AsyncClient):
    resp = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "test-password-123"},
    )
    assert resp.status_code == 200, resp.text
    return client
