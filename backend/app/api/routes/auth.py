from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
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
from app.services.activity import log_activity

router = APIRouter(prefix="/auth")
settings = get_settings()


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


@router.post("/login", response_model=SessionOut)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    _: None = Depends(auth_rate_limit),
) -> SessionOut:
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

    # Transparent upgrade bcrypt → argon2id on successful login
    if needs_password_rehash(admin.password_hash):
        admin.password_hash = hash_password(body.password)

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
    return SessionOut(admin=AdminOut.model_validate(admin), expires_at=session.expires_at)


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
