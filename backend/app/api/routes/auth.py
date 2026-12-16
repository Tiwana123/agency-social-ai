from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.api.rate_limit import auth_rate_limit, client_ip
from app.core.config import get_settings
from app.core.security import (
    cookie_secure_flag,
    generate_session_token,
    hash_password,
    hash_token,
    needs_password_rehash,
    session_expiry,
    verify_password,
)
from app.db.models import ActivityCategory, Admin, Session
from app.schemas.auth import AdminOut, LoginRequest, SessionOut
from app.services import mfa as mfa_service
from app.services.activity import log_activity
from app.services.queue import get_pool

router = APIRouter(prefix="/auth")
settings = get_settings()


class MfaCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class MfaLoginVerify(BaseModel):
    mfa_token: str = Field(min_length=16, max_length=128)
    code: str = Field(min_length=6, max_length=8)


class MfaDisableRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    code: str = Field(min_length=6, max_length=8)


def _set_session_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=cookie_secure_flag(),
        samesite="lax",
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=cookie_secure_flag(),
        samesite="lax",
    )


async def _store_mfa_challenge(admin_id: str, raw_token: str) -> None:
    pool = await get_pool()
    key = f"mfa_chal:{hash_token(raw_token)}"
    # Prefer Redis; fall back to short-lived cookie-less memory via redis client
    if pool is not None:
        # arq pool supports .set via underlying redis
        try:
            await pool.set(key, admin_id, ex=300)
            return
        except Exception:  # noqa: BLE001
            pass
    from redis.asyncio import from_url

    r = from_url(get_settings().redis_url, decode_responses=True)
    try:
        await r.set(key, admin_id, ex=300)
    finally:
        await r.aclose()


async def _get_mfa_challenge(raw_token: str) -> str | None:
    key = f"mfa_chal:{hash_token(raw_token)}"
    from redis.asyncio import from_url

    r = from_url(get_settings().redis_url, decode_responses=True)
    try:
        return await r.get(key)
    finally:
        await r.aclose()


async def _clear_mfa_challenge(raw_token: str) -> None:
    key = f"mfa_chal:{hash_token(raw_token)}"
    from redis.asyncio import from_url

    r = from_url(get_settings().redis_url, decode_responses=True)
    try:
        await r.delete(key)
    finally:
        await r.aclose()


async def _create_session(
    db: DbSession, request: Request, response: Response, admin: Admin
) -> SessionOut:
    if needs_password_rehash(admin.password_hash):
        # password not available here — skip
        pass
    raw_token = generate_session_token()
    session = Session(
        admin_id=admin.id,
        token_hash=hash_token(raw_token),
        expires_at=session_expiry(),
        user_agent=(request.headers.get("user-agent") or "")[:512],
        ip_address=client_ip(request)[:64],
    )
    db.add(session)
    await log_activity(
        db,
        action="login",
        message=f"Admin {admin.email} signed in",
        category=ActivityCategory.auth,
        admin_id=admin.id,
    )
    await db.flush()
    _set_session_cookie(response, raw_token)
    return SessionOut(
        admin=AdminOut.model_validate(admin),
        expires_at=session.expires_at,
        mfa_required=False,
        mfa_enabled=bool(admin.mfa_enabled),
    )


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    _: None = Depends(auth_rate_limit),
) -> SessionOut | dict:
    result = await db.execute(
        select(Admin).where(Admin.email == body.email.lower().strip(), Admin.is_active.is_(True))
    )
    admin = result.scalar_one_or_none()
    if admin is None or not verify_password(body.password, admin.password_hash):
        await log_activity(
            db,
            action="login_failed",
            message=f"Failed login for {body.email.lower().strip()} from {client_ip(request)}",
            category=ActivityCategory.auth,
            meta={"ip": client_ip(request)},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if needs_password_rehash(admin.password_hash):
        admin.password_hash = hash_password(body.password)

    cfg = get_settings()
    if admin.mfa_enabled:
        challenge = mfa_service.new_mfa_challenge_token()
        await _store_mfa_challenge(str(admin.id), challenge)
        await log_activity(
            db,
            action="login_mfa_challenge",
            message=f"MFA challenge issued for {admin.email}",
            category=ActivityCategory.auth,
            admin_id=admin.id,
        )
        return {
            "mfa_required": True,
            "mfa_token": challenge,
            "expires_in": 300,
            "message": "Enter authenticator code to complete sign-in",
        }

    if cfg.mfa_required and not admin.mfa_enabled:
        # Allow login but signal that MFA setup is mandatory
        out = await _create_session(db, request, response, admin)
        return SessionOut(
            admin=out.admin,
            expires_at=out.expires_at,
            mfa_required=True,
            mfa_enabled=False,
            message="MFA setup required — enable TOTP in Settings",
        )

    return await _create_session(db, request, response, admin)


@router.post("/mfa/verify", response_model=SessionOut)
async def mfa_verify_login(
    body: MfaLoginVerify,
    request: Request,
    response: Response,
    db: DbSession,
    _: None = Depends(auth_rate_limit),
) -> SessionOut:
    admin_id = await _get_mfa_challenge(body.mfa_token)
    if not admin_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="MFA challenge expired")
    admin = await db.get(Admin, admin_id)
    if admin is None or not admin.is_active or not admin.mfa_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid MFA challenge")
    secret = mfa_service.load_secret(admin)
    if not secret or not mfa_service.verify_totp(secret, body.code):
        await log_activity(
            db,
            action="login_mfa_failed",
            message=f"Invalid MFA code for {admin.email}",
            category=ActivityCategory.auth,
            admin_id=admin.id,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid MFA code")
    await _clear_mfa_challenge(body.mfa_token)
    return await _create_session(db, request, response, admin)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: DbSession,
    admin: CurrentAdmin,
) -> dict[str, str]:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        result = await db.execute(select(Session).where(Session.token_hash == hash_token(token)))
        session = result.scalar_one_or_none()
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)
    _clear_session_cookie(response)
    await log_activity(
        db,
        action="logout",
        message=f"Admin {admin.email} signed out",
        category=ActivityCategory.auth,
        admin_id=admin.id,
    )
    return {"message": "Logged out"}


@router.get("/me", response_model=AdminOut)
async def me(admin: CurrentAdmin) -> AdminOut:
    return AdminOut.model_validate(admin)


@router.get("/mfa/status")
async def mfa_status(admin: CurrentAdmin) -> dict:
    cfg = get_settings()
    return {
        "mfa_enabled": bool(admin.mfa_enabled),
        "mfa_required": cfg.mfa_required,
        "confirmed_at": admin.mfa_confirmed_at.isoformat() if admin.mfa_confirmed_at else None,
    }


@router.post("/mfa/setup")
async def mfa_setup(db: DbSession, admin: CurrentAdmin) -> dict:
    """Begin MFA enrollment — returns otpauth URI once; secret never logged."""
    secret = mfa_service.generate_mfa_secret()
    row = (await db.execute(select(Admin).where(Admin.id == admin.id))).scalar_one()
    mfa_service.store_secret_on_admin(row, secret)
    row.mfa_enabled = False
    row.mfa_confirmed_at = None
    await db.flush()
    await log_activity(
        db,
        action="mfa_setup_started",
        message="Admin started MFA enrollment",
        category=ActivityCategory.auth,
        admin_id=admin.id,
    )
    return {
        "otpauth_uri": mfa_service.provisioning_uri(email=admin.email, secret=secret),
        "secret": secret,  # shown once for manual entry; not re-fetchable
        "message": "Scan with an authenticator app, then confirm with /api/auth/mfa/enable",
    }


@router.post("/mfa/enable")
async def mfa_enable(body: MfaCodeRequest, db: DbSession, admin: CurrentAdmin) -> dict:
    row = (await db.execute(select(Admin).where(Admin.id == admin.id))).scalar_one()
    secret = mfa_service.load_secret(row)
    if not secret:
        raise HTTPException(status_code=400, detail="Call /api/auth/mfa/setup first")
    if not mfa_service.verify_totp(secret, body.code):
        raise HTTPException(status_code=400, detail="Invalid MFA code")
    mfa_service.enable_mfa(row)
    await db.flush()
    await log_activity(
        db,
        action="mfa_enabled",
        message="Admin enabled MFA",
        category=ActivityCategory.auth,
        admin_id=admin.id,
    )
    return {"mfa_enabled": True}


@router.post("/mfa/disable")
async def mfa_disable(body: MfaDisableRequest, db: DbSession, admin: CurrentAdmin) -> dict:
    if get_settings().mfa_required:
        raise HTTPException(status_code=400, detail="MFA is required and cannot be disabled")
    row = (await db.execute(select(Admin).where(Admin.id == admin.id))).scalar_one()
    if not verify_password(body.password, row.password_hash):
        raise HTTPException(status_code=400, detail="Invalid password")
    secret = mfa_service.load_secret(row)
    if row.mfa_enabled and (not secret or not mfa_service.verify_totp(secret, body.code)):
        raise HTTPException(status_code=400, detail="Invalid MFA code")
    mfa_service.disable_mfa(row)
    await db.flush()
    await log_activity(
        db,
        action="mfa_disabled",
        message="Admin disabled MFA",
        category=ActivityCategory.auth,
        admin_id=admin.id,
    )
    return {"mfa_enabled": False}
