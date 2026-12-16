from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, generate_oauth_state
from app.db.models import (
    AccountConnectionStatus,
    ActivityCategory,
    BrandStatus,
    MetaPendingSelection,
    OAuthState,
    SocialAccount,
    SocialPlatform,
)
from app.services.activity import log_activity

settings = get_settings()


def oauth_configured() -> bool:
    return bool(settings.meta_app_id and settings.meta_app_secret)


def build_oauth_url(state: str) -> str:
    if not oauth_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Meta App ID/Secret not configured. Set META_APP_ID and META_APP_SECRET.",
        )
    params = {
        "client_id": settings.meta_app_id,
        "redirect_uri": settings.meta_redirect_uri,
        "state": state,
        "scope": ",".join(settings.meta_scopes_list),
        "response_type": "code",
    }
    return f"https://www.facebook.com/{settings.meta_api_version}/dialog/oauth?{urlencode(params)}"


async def start_oauth(db: AsyncSession, brand_id: uuid.UUID, admin_id: uuid.UUID) -> dict[str, str]:
    state = generate_oauth_state()
    db.add(
        OAuthState(
            state=state,
            brand_id=brand_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
    )
    await db.flush()
    await log_activity(
        db,
        action="meta_oauth_started",
        message="Meta OAuth initiated",
        category=ActivityCategory.meta,
        brand_id=brand_id,
        admin_id=admin_id,
    )
    return {"authorize_url": build_oauth_url(state), "state": state}


async def exchange_code(code: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"https://graph.facebook.com/{settings.meta_api_version}/oauth/access_token",
            params={
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "redirect_uri": settings.meta_redirect_uri,
                "code": code,
            },
        )
        data = resp.json()
        if resp.status_code >= 400 or "access_token" not in data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Meta token exchange failed: {data}",
            )

        # Long-lived user token
        ll = await client.get(
            f"https://graph.facebook.com/{settings.meta_api_version}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "fb_exchange_token": data["access_token"],
            },
        )
        ll_data = ll.json()
        token = ll_data.get("access_token") or data["access_token"]
        expires_in = ll_data.get("expires_in") or data.get("expires_in")
        return {"access_token": token, "expires_in": expires_in}


async def fetch_pages(user_token: str) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"https://graph.facebook.com/{settings.meta_api_version}/me/accounts",
            params={
                "access_token": user_token,
                "fields": "id,name,access_token,instagram_business_account{id,username,name}",
            },
        )
        data = resp.json()
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to list pages: {data}",
            )
        return data.get("data") or []


async def handle_oauth_callback(
    db: AsyncSession, code: str, state: str
) -> dict[str, Any]:
    result = await db.execute(select(OAuthState).where(OAuthState.state == state))
    oauth_state = result.scalar_one_or_none()
    if oauth_state is None or oauth_state.consumed_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OAuth state")
    expires = oauth_state.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OAuth state expired")

    oauth_state.consumed_at = datetime.now(timezone.utc)
    token_data = await exchange_code(code)
    pages = await fetch_pages(token_data["access_token"])
    # Never persist plaintext page access tokens in JSONB
    pages_safe: list[dict[str, Any]] = []
    for p in pages:
        ig = p.get("instagram_business_account") or {}
        pages_safe.append(
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "access_token_encrypted": encrypt_secret(p["access_token"])
                if p.get("access_token")
                else "",
                "instagram_business_account": {
                    "id": ig.get("id"),
                    "username": ig.get("username"),
                    "name": ig.get("name"),
                }
                if ig
                else {},
            }
        )

    pending = MetaPendingSelection(
        brand_id=oauth_state.brand_id,
        user_token_encrypted=encrypt_secret(token_data["access_token"]),
        pages_json=pages_safe,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(pending)
    await db.flush()
    await log_activity(
        db,
        action="meta_oauth_callback",
        message=f"OAuth completed; {len(pages)} page(s) available for selection",
        category=ActivityCategory.meta,
        brand_id=oauth_state.brand_id,
    )
    return {
        "brand_id": str(oauth_state.brand_id),
        "pending_id": str(pending.id),
        "pages": [
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "instagram": (p.get("instagram_business_account") or {}),
            }
            for p in pages_safe
        ],
    }


async def select_accounts(
    db: AsyncSession,
    brand_id: uuid.UUID,
    pending_id: uuid.UUID,
    page_id: str,
    include_instagram: bool,
    admin_id: uuid.UUID,
) -> list[SocialAccount]:
    result = await db.execute(
        select(MetaPendingSelection).where(
            MetaPendingSelection.id == pending_id,
            MetaPendingSelection.brand_id == brand_id,
        )
    )
    pending = result.scalar_one_or_none()
    if pending is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending selection not found")
    expires = pending.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selection expired; reconnect")

    page = next((p for p in (pending.pages_json or []) if p.get("id") == page_id), None)
    if page is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Page not in pending list")

    page_token = ""
    if page.get("access_token_encrypted"):
        try:
            page_token = decrypt_secret(page["access_token_encrypted"])
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Page token unavailable"
            ) from exc
    elif page.get("access_token"):
        # Legacy pending rows (pre-hardening) — accept once then require reconnect
        page_token = page.get("access_token") or ""
    if not page_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Page token missing")

    accounts: list[SocialAccount] = []

    # Cross-brand uniqueness: refuse if another brand already owns this Page/IG id
    conflict_fb = await db.execute(
        select(SocialAccount).where(
            SocialAccount.platform == SocialPlatform.facebook,
            SocialAccount.external_id == page_id,
            SocialAccount.brand_id != brand_id,
        )
    )
    if conflict_fb.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This Facebook Page is already connected to another brand",
        )

    # Upsert Facebook page
    existing_fb = await db.execute(
        select(SocialAccount).where(
            SocialAccount.brand_id == brand_id,
            SocialAccount.platform == SocialPlatform.facebook,
            SocialAccount.external_id == page_id,
        )
    )
    fb = existing_fb.scalar_one_or_none()
    if fb is None:
        fb = SocialAccount(
            brand_id=brand_id,
            platform=SocialPlatform.facebook,
            external_id=page_id,
        )
        db.add(fb)
    fb.name = page.get("name") or ""
    fb.page_id = page_id
    fb.access_token_encrypted = encrypt_secret(page_token)
    fb.status = AccountConnectionStatus.connected
    fb.last_error = None
    accounts.append(fb)

    ig = page.get("instagram_business_account") or {}
    if include_instagram and ig.get("id"):
        conflict_ig = await db.execute(
            select(SocialAccount).where(
                SocialAccount.platform == SocialPlatform.instagram,
                SocialAccount.external_id == ig["id"],
                SocialAccount.brand_id != brand_id,
            )
        )
        if conflict_ig.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Instagram account is already connected to another brand",
            )
        existing_ig = await db.execute(
            select(SocialAccount).where(
                SocialAccount.brand_id == brand_id,
                SocialAccount.platform == SocialPlatform.instagram,
                SocialAccount.external_id == ig["id"],
            )
        )
        ig_acc = existing_ig.scalar_one_or_none()
        if ig_acc is None:
            ig_acc = SocialAccount(
                brand_id=brand_id,
                platform=SocialPlatform.instagram,
                external_id=ig["id"],
            )
            db.add(ig_acc)
        ig_acc.name = ig.get("name") or ig.get("username") or ""
        ig_acc.username = ig.get("username")
        ig_acc.page_id = page_id
        ig_acc.ig_business_id = ig["id"]
        ig_acc.access_token_encrypted = encrypt_secret(page_token)
        ig_acc.status = AccountConnectionStatus.connected
        ig_acc.last_error = None
        accounts.append(ig_acc)

    from app.db.models import Brand

    brand = await db.get(Brand, brand_id)
    if brand:
        brand.status = BrandStatus.active
        brand.setup_complete = True

    await db.delete(pending)
    await db.flush()
    await log_activity(
        db,
        action="meta_accounts_linked",
        message=f"Linked page {page.get('name')} (IG={include_instagram})",
        category=ActivityCategory.meta,
        brand_id=brand_id,
        admin_id=admin_id,
    )
    return accounts


async def disconnect_account(
    db: AsyncSession, brand_id: uuid.UUID, account_id: uuid.UUID, admin_id: uuid.UUID
) -> None:
    result = await db.execute(
        select(SocialAccount).where(
            SocialAccount.id == account_id, SocialAccount.brand_id == brand_id
        )
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    account.access_token_encrypted = None
    account.status = AccountConnectionStatus.disconnected
    account.last_error = None
    await db.flush()
    await log_activity(
        db,
        action="meta_account_disconnected",
        message=f"Disconnected {account.platform.value} account {account.name}",
        category=ActivityCategory.meta,
        brand_id=brand_id,
        admin_id=admin_id,
    )
