"""Security hardening tests — own app only, no external targets."""

from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.core.ssrf import assert_public_http_url
from app.core.startup_checks import assert_secure_production_config, validate_password_strength
from app.db.models import Brand, BrandStatus


@pytest.mark.asyncio
async def test_unauthenticated_api_rejected(client: AsyncClient):
    for path in (
        "/api/brands",
        "/api/inbox",
        "/api/activity",
        "/api/ops/overview",
        "/api/system/health",
        "/api/settings/app-config",
    ):
        resp = await client.get(path)
        assert resp.status_code in {401, 403}, f"{path} -> {resp.status_code}"


@pytest.mark.asyncio
async def test_login_brute_force_rate_limit(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "3")
    get_settings.cache_clear()
    # Hit limit with bad passwords
    codes = []
    for i in range(5):
        resp = await client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": f"wrong-password-{i}xx"},
        )
        codes.append(resp.status_code)
    get_settings.cache_clear()
    assert 429 in codes
    assert all(c in {401, 429} for c in codes)


def test_password_strength_and_argon2():
    with pytest.raises(ValueError):
        validate_password_strength("short")
    with pytest.raises(ValueError):
        validate_password_strength("alllowercase1")
    validate_password_strength("GoodPassw0rd!")
    hashed = hash_password("GoodPassw0rd!")
    assert hashed.startswith("$argon2")
    assert verify_password("GoodPassw0rd!", hashed)
    assert not verify_password("nope", hashed)


def test_ssrf_blocks_private_and_metadata():
    from fastapi import HTTPException

    for bad in (
        "http://127.0.0.1/",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "file:///etc/passwd",
        "ftp://example.com/",
    ):
        with pytest.raises(HTTPException):
            assert_public_http_url(bad)

    # Public hostname should pass DNS check (example.com resolves publicly)
    ok = assert_public_http_url("https://example.com/path")
    assert ok.startswith("https://")


def test_production_refuses_weak_secrets(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("SECRET_KEY", "dev-secret-change-me")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", "")
    monkeypatch.setenv("ADMIN_PASSWORD", "change-me-strong-password")
    get_settings.cache_clear()
    settings = get_settings()
    with pytest.raises(RuntimeError):
        assert_secure_production_config(settings)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_webhook_rejects_unsigned(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("META_APP_SECRET", "test-meta-secret-value-32chars!!")
    get_settings.cache_clear()
    # Also clear module-level cached settings used by verify_meta_signature
    from app.core import security as sec

    get_settings.cache_clear()
    resp = await client.post("/api/meta/webhook", json={"object": "page", "entry": []})
    assert resp.status_code == 403, resp.text
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_webhook_accepts_valid_signature(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    secret = "test-meta-secret-value-32chars!!"
    monkeypatch.setenv("META_APP_SECRET", secret)
    get_settings.cache_clear()
    body = json.dumps({"object": "page", "entry": []}).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    resp = await client.post(
        "/api/meta/webhook",
        content=body,
        headers={
            "content-type": "application/json",
            "x-hub-signature-256": f"sha256={sig}",
        },
    )
    assert resp.status_code == 200, resp.text
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_webhook_unconfigured_without_secret(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("META_APP_SECRET", "")
    get_settings.cache_clear()
    resp = await client.post("/api/meta/webhook", json={"object": "page", "entry": []})
    assert resp.status_code == 503
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_cross_brand_idor_conversation(
    auth_client: AsyncClient, db_session: AsyncSession
):
    b1 = (await auth_client.post("/api/brands", json={"name": "Iso Brand A"})).json()
    b2 = (await auth_client.post("/api/brands", json={"name": "Iso Brand B"})).json()
    # Seed knowledge on B1
    k = await auth_client.post(
        f"/api/brands/{b1['id']}/knowledge",
        json={"title": "Secret A", "content": "brand-a-only", "approval_status": "approved"},
    )
    assert k.status_code == 201
    kid = k.json()["id"]
    cross = await auth_client.get(f"/api/brands/{b2['id']}/knowledge/{kid}")
    assert cross.status_code == 404

    # Random UUID conversation
    fake = await auth_client.get(f"/api/conversations/{uuid4()}/messages")
    assert fake.status_code in {404, 405, 422}


@pytest.mark.asyncio
async def test_settings_do_not_leak_secrets(auth_client: AsyncClient):
    cfg = await auth_client.get("/api/settings/app-config")
    assert cfg.status_code == 200
    body = cfg.json()
    blob = json.dumps(body).lower()
    assert "ai_api_key" not in body
    assert "meta_app_secret" not in body
    assert body.get("ai_key_configured") in {True, False}
    assert "sk-" not in blob

    meta = await auth_client.get("/api/settings/meta-setup")
    assert meta.status_code == 200
    m = meta.json()
    assert "webhook_verify_token_hint" not in m
    assert "webhook_verify_token_set" in m
    assert m.get("app_secret_set") in {True, False}


@pytest.mark.asyncio
async def test_security_headers_present(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert "content-security-policy" in {k.lower() for k in resp.headers.keys()}


@pytest.mark.asyncio
async def test_malicious_upload_rejected(auth_client: AsyncClient):
    brand = (await auth_client.post("/api/brands", json={"name": "Upload Guard"})).json()
    files = {"file": ("evil.exe", b"MZ\x90\x00not-a-pdf", "application/octet-stream")}
    resp = await auth_client.post(f"/api/brands/{brand['id']}/knowledge/upload", files=files)
    assert resp.status_code == 400

    files2 = {"file": ("fake.pdf", b"not-a-real-pdf", "application/pdf")}
    resp2 = await auth_client.post(f"/api/brands/{brand['id']}/knowledge/upload", files=files2)
    assert resp2.status_code == 400


@pytest.mark.asyncio
async def test_ssrf_url_extract_blocked(auth_client: AsyncClient):
    brand = (await auth_client.post("/api/brands", json={"name": "SSRF Guard"})).json()
    resp = await auth_client.post(
        f"/api/brands/{brand['id']}/knowledge/from-url",
        data={"url": "http://127.0.0.1:5432/"},
    )
    assert resp.status_code == 400
    resp2 = await auth_client.post(
        f"/api/brands/{brand['id']}/knowledge/from-url",
        data={"url": "http://169.254.169.254/latest/meta-data/"},
    )
    assert resp2.status_code == 400
