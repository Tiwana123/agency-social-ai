"""Residual security fixes: MFA, page uniqueness, malware scan, redis rate limits."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
import pyotp
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import AccountConnectionStatus, Admin, SocialAccount, SocialPlatform
from app.services.malware_scan import clamav_available, scan_bytes
from app.services.mfa import enable_mfa, generate_mfa_secret, store_secret_on_admin


@pytest.mark.asyncio
async def test_mfa_login_challenge_and_verify(auth_client: AsyncClient, db_session: AsyncSession, client: AsyncClient):
    # Enable MFA on admin
    admin = (await db_session.execute(select(Admin))).scalar_one()
    secret = generate_mfa_secret()
    store_secret_on_admin(admin, secret)
    enable_mfa(admin)
    await db_session.commit()

    # Fresh client without session
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "test-password-123"},
    )
    assert login.status_code == 200, login.text
    body = login.json()
    assert body.get("mfa_required") is True
    assert body.get("mfa_token")

    bad = await client.post(
        "/api/auth/mfa/verify",
        json={"mfa_token": body["mfa_token"], "code": "000000"},
    )
    assert bad.status_code == 401

    # Same challenge remains usable after a failed code
    code = pyotp.TOTP(secret).now()
    ok = await client.post(
        "/api/auth/mfa/verify",
        json={"mfa_token": body["mfa_token"], "code": code},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["admin"]["email"] == "admin@example.com"
    assert ok.json()["admin"]["mfa_enabled"] is True


@pytest.mark.asyncio
async def test_social_account_global_uniqueness(auth_client: AsyncClient, db_session: AsyncSession):
    b1 = (await auth_client.post("/api/brands", json={"name": "Page Owner A"})).json()
    b2 = (await auth_client.post("/api/brands", json={"name": "Page Owner B"})).json()
    page_ext = f"page_{uuid4().hex[:10]}"
    a1 = SocialAccount(
        brand_id=UUID(b1["id"]),
        platform=SocialPlatform.facebook,
        external_id=page_ext,
        page_id=page_ext,
        name="Page A",
        status=AccountConnectionStatus.connected,
    )
    db_session.add(a1)
    await db_session.commit()

    dup = SocialAccount(
        brand_id=UUID(b2["id"]),
        platform=SocialPlatform.facebook,
        external_id=page_ext,
        page_id=page_ext,
        name="Page B conflict",
        status=AccountConnectionStatus.connected,
    )
    db_session.add(dup)
    with pytest.raises(Exception):
        await db_session.commit()
    await db_session.rollback()


def test_malware_scan_blocks_eicar_and_exe():
    # Heuristic blocks PE
    with pytest.raises(Exception):
        scan_bytes(b"MZ\x90\x00fake-pe", filename="virus.exe")

    # Clean text should pass heuristics (ClamAV may or may not run in CI)
    result = scan_bytes(b"Hello knowledge document about serums.", filename="note.txt")
    assert result["ok"] is True

    if clamav_available():
        # EICAR test string
        eicar = (
            b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
        )
        from fastapi import HTTPException

        with pytest.raises(HTTPException):
            scan_bytes(eicar, filename="eicar.com")


@pytest.mark.asyncio
async def test_redis_rate_limit_auth(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "3")
    monkeypatch.setenv("RATE_LIMIT_USE_REDIS", "true")
    get_settings.cache_clear()
    # reset redis failure flag
    import app.api.rate_limit as rl

    rl._redis = None
    rl._redis_failed = False

    codes = []
    for i in range(5):
        resp = await client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": f"wrong-password-{i}-xx"},
        )
        codes.append(resp.status_code)
    get_settings.cache_clear()
    assert 429 in codes
