from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.core.config import get_settings
from app.core.security import verify_meta_signature
from app.db.brand_scope import get_brand_or_404
from app.db.models import AccountConnectionStatus, SocialAccount
from app.schemas.common import MessageResponse
from app.services import meta_oauth
from app.services.webhooks import process_meta_webhook

router = APIRouter(prefix="/meta")
settings = get_settings()


class SelectAccountsRequest(BaseModel):
    pending_id: UUID
    page_id: str = Field(min_length=1)
    include_instagram: bool = True


class SocialAccountOut(BaseModel):
    id: UUID
    brand_id: UUID
    platform: str
    external_id: str
    name: str
    username: str | None
    page_id: str | None
    ig_business_id: str | None
    status: AccountConnectionStatus
    last_error: str | None
    token_present: bool

    model_config = {"from_attributes": True}


@router.get("/status")
async def meta_status(_: CurrentAdmin) -> dict:
    return {
        "configured": meta_oauth.oauth_configured(),
        "app_id_set": bool(settings.meta_app_id),
        "redirect_uri": settings.meta_redirect_uri,
        "api_version": settings.meta_api_version,
        "scopes": settings.meta_scopes_list,
    }


@router.get("/brands/{brand_id}/accounts")
async def list_accounts(brand_id: UUID, db: DbSession, _: CurrentAdmin) -> list[SocialAccountOut]:
    await get_brand_or_404(db, brand_id)
    result = await db.execute(select(SocialAccount).where(SocialAccount.brand_id == brand_id))
    accounts = list(result.scalars().all())
    return [
        SocialAccountOut(
            id=a.id,
            brand_id=a.brand_id,
            platform=a.platform.value,
            external_id=a.external_id,
            name=a.name,
            username=a.username,
            page_id=a.page_id,
            ig_business_id=a.ig_business_id,
            status=a.status,
            last_error=a.last_error,
            token_present=bool(a.access_token_encrypted),
        )
        for a in accounts
    ]


@router.post("/brands/{brand_id}/oauth/start")
async def oauth_start(brand_id: UUID, db: DbSession, admin: CurrentAdmin) -> dict:
    brand = await get_brand_or_404(db, brand_id)
    if brand.is_demo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "This is a fictional DEMO brand. Create a real brand (not demo) to connect Meta, "
                "or remove demo data in Settings when you are ready for live clients."
            ),
        )
    return await meta_oauth.start_oauth(db, brand_id, admin.id)


@router.get("/oauth/callback")
async def oauth_callback(
    db: DbSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
):
    if error:
        dest = f"{settings.frontend_url}/brands?meta_error={error}"
        return RedirectResponse(dest)
    if not code or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing code/state")
    result = await meta_oauth.handle_oauth_callback(db, code, state)
    # Redirect to frontend account selection
    dest = (
        f"{settings.frontend_url}/brands/{result['brand_id']}/social-accounts"
        f"?pending_id={result['pending_id']}"
    )
    return RedirectResponse(dest)


@router.get("/brands/{brand_id}/oauth/pending/{pending_id}")
async def get_pending(
    brand_id: UUID, pending_id: UUID, db: DbSession, _: CurrentAdmin
) -> dict:
    from app.db.models import MetaPendingSelection

    await get_brand_or_404(db, brand_id)
    result = await db.execute(
        select(MetaPendingSelection).where(
            MetaPendingSelection.id == pending_id,
            MetaPendingSelection.brand_id == brand_id,
        )
    )
    pending = result.scalar_one_or_none()
    if pending is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending not found")
    pages = [
        {
            "id": p.get("id"),
            "name": p.get("name"),
            "instagram": p.get("instagram_business_account") or {},
        }
        for p in (pending.pages_json or [])
    ]
    return {"pending_id": str(pending.id), "pages": pages}


@router.post("/brands/{brand_id}/oauth/select")
async def select_accounts(
    brand_id: UUID, body: SelectAccountsRequest, db: DbSession, admin: CurrentAdmin
) -> list[SocialAccountOut]:
    await get_brand_or_404(db, brand_id)
    accounts = await meta_oauth.select_accounts(
        db,
        brand_id,
        body.pending_id,
        body.page_id,
        body.include_instagram,
        admin.id,
    )
    return [
        SocialAccountOut(
            id=a.id,
            brand_id=a.brand_id,
            platform=a.platform.value,
            external_id=a.external_id,
            name=a.name,
            username=a.username,
            page_id=a.page_id,
            ig_business_id=a.ig_business_id,
            status=a.status,
            last_error=a.last_error,
            token_present=bool(a.access_token_encrypted),
        )
        for a in accounts
    ]


@router.post("/brands/{brand_id}/accounts/{account_id}/disconnect", response_model=MessageResponse)
async def disconnect(
    brand_id: UUID, account_id: UUID, db: DbSession, admin: CurrentAdmin
) -> MessageResponse:
    await meta_oauth.disconnect_account(db, brand_id, account_id, admin.id)
    return MessageResponse(message="Account disconnected")


@router.get("/webhook")
async def webhook_verify(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_verify_token: str | None = Query(None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
):
    import hmac as _hmac

    cfg = get_settings()
    expected = (cfg.meta_webhook_verify_token or "").strip()
    provided = (hub_verify_token or "").strip()
    if (
        hub_mode == "subscribe"
        and expected
        and provided
        and _hmac.compare_digest(provided, expected)
        and hub_challenge is not None
    ):
        return PlainTextResponse(content=hub_challenge)
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification failed")


@router.post("/webhook")
async def webhook_receive(request: Request, db: DbSession):
    import json as _json

    cfg = get_settings()
    raw = await request.body()
    signature = request.headers.get("x-hub-signature-256")
    # Always require a configured app secret + valid signature (fail closed)
    if not (cfg.meta_app_secret or "").strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook not configured",
        )
    if not verify_meta_signature(raw, signature):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")
    try:
        payload = _json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, _json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid payload")
    result = await process_meta_webhook(db, payload)
    return {"ok": True, **result}
