from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.db.models import Brand, Conversation, MessageChannel, SocialAccount, SocialPlatform

settings = get_settings()


async def _page_token_for_conversation(
    db: AsyncSession, conv: Conversation
) -> tuple[SocialAccount | None, str | None]:
    platform = conv.platform
    result = await db.execute(
        select(SocialAccount).where(
            SocialAccount.brand_id == conv.brand_id,
            SocialAccount.platform == platform,
        )
    )
    account = result.scalars().first()
    if account is None or not account.access_token_encrypted:
        return account, None
    return account, decrypt_secret(account.access_token_encrypted)


async def send_outbound_message(
    db: AsyncSession, conv: Conversation, body: str
) -> dict[str, Any]:
    """Send via Meta Graph when credentials + account exist; otherwise queue locally."""
    brand = await db.get(Brand, conv.brand_id)
    brand_settings = (brand.settings or {}) if brand else {}
    if brand and brand.is_demo:
        # Demo brands never call Meta — simulate a successful local send
        return {
            "status": "demo_local",
            "reason": "Demo brand — message stored locally (Meta not called)",
            "external_id": f"demo_out_{conv.id}",
            "body_preview": body[:80],
        }
    if brand and brand_settings.get("poc_simulated"):
        # Real POC brand before Meta connect — store locally, never claim Meta delivery
        return {
            "status": "poc_local",
            "reason": "POC simulated social — Meta not connected; message stored locally only",
            "external_id": f"poc_out_{conv.id}",
            "body_preview": body[:80],
        }

    account, token = await _page_token_for_conversation(db, conv)
    if not token or not account:
        return {
            "status": "queued_local",
            "reason": "No connected Meta account or token for this brand/platform",
            "external_id": None,
        }

    if not settings.meta_app_id:
        return {
            "status": "queued_local",
            "reason": "META_APP_ID not configured",
            "external_id": None,
        }

    api = f"https://graph.facebook.com/{settings.meta_api_version}"
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if conv.channel in (MessageChannel.fb_messenger, MessageChannel.ig_dm):
                # Messenger / IG messaging API
                page_id = account.page_id or account.external_id
                payload = {
                    "recipient": {"id": conv.customer_key},
                    "messaging_type": "RESPONSE",
                    "message": {"text": body},
                }
                resp = await client.post(
                    f"{api}/{page_id}/messages",
                    params={"access_token": token},
                    json=payload,
                )
                data = resp.json()
                if resp.status_code >= 400:
                    return {"status": "error", "error": data, "external_id": None}
                return {
                    "status": "sent",
                    "external_id": data.get("message_id") or data.get("id"),
                    "response": data,
                }

            if conv.channel in (MessageChannel.fb_comment, MessageChannel.ig_comment):
                # Private reply where supported — reply to comment id
                comment_id = conv.external_thread_id
                resp = await client.post(
                    f"{api}/{comment_id}/private_replies",
                    params={"access_token": token},
                    json={"message": body},
                )
                data = resp.json()
                if resp.status_code >= 400:
                    # Fall back to public comment reply
                    resp2 = await client.post(
                        f"{api}/{comment_id}/comments",
                        params={"access_token": token},
                        json={"message": body},
                    )
                    data2 = resp2.json()
                    if resp2.status_code >= 400:
                        return {"status": "error", "error": data2, "external_id": None}
                    return {
                        "status": "sent_public_reply",
                        "external_id": data2.get("id"),
                        "response": data2,
                    }
                return {
                    "status": "sent_private_reply",
                    "external_id": data.get("id"),
                    "response": data,
                }
    except httpx.HTTPError as exc:
        return {"status": "error", "error": str(exc), "external_id": None}

    return {"status": "unsupported_channel", "external_id": None}


async def hide_comment(db: AsyncSession, brand_id, comment_id: str, platform: SocialPlatform) -> dict[str, Any]:
    """Hide (never delete) a comment via Graph API."""
    result = await db.execute(
        select(SocialAccount).where(
            SocialAccount.brand_id == brand_id,
            SocialAccount.platform == platform,
        )
    )
    account = result.scalars().first()
    if not account or not account.access_token_encrypted:
        return {"status": "skipped", "reason": "No token"}
    token = decrypt_secret(account.access_token_encrypted)
    api = f"https://graph.facebook.com/{settings.meta_api_version}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{api}/{comment_id}",
            params={"access_token": token},
            data={"is_hidden": "true"},
        )
        data = resp.json()
        return {"status": "hidden" if resp.status_code < 400 else "error", "response": data}
