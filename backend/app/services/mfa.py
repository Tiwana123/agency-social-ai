"""Admin TOTP MFA helpers. Secrets stay Fernet-encrypted at rest."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

import pyotp

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret
from app.db.models import Admin


def generate_mfa_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(*, email: str, secret: str) -> str:
    settings = get_settings()
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=settings.mfa_issuer)


def verify_totp(secret: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) not in {6, 8}:
        return False
    totp = pyotp.TOTP(secret)
    return bool(totp.verify(code, valid_window=1))


def store_secret_on_admin(admin: Admin, secret: str) -> None:
    admin.mfa_secret_encrypted = encrypt_secret(secret)


def load_secret(admin: Admin) -> str | None:
    if not admin.mfa_secret_encrypted:
        return None
    try:
        return decrypt_secret(admin.mfa_secret_encrypted)
    except ValueError:
        return None


def enable_mfa(admin: Admin) -> None:
    admin.mfa_enabled = True
    admin.mfa_confirmed_at = datetime.now(timezone.utc)


def disable_mfa(admin: Admin) -> None:
    admin.mfa_enabled = False
    admin.mfa_secret_encrypted = None
    admin.mfa_confirmed_at = None


def new_mfa_challenge_token() -> str:
    return secrets.token_urlsafe(32)
