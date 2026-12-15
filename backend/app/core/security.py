from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from passlib.context import CryptContext

from app.core.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def generate_session_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_expiry(hours: int | None = None) -> datetime:
    settings = get_settings()
    ttl = hours if hours is not None else settings.session_ttl_hours
    return datetime.now(timezone.utc) + timedelta(hours=ttl)


def _fernet() -> Fernet:
    settings = get_settings()
    key = settings.token_encryption_key.strip()
    if not key:
        # Deterministic fallback for local/dev only — never use in production without setting key
        derived = hashlib.sha256(settings.secret_key.encode("utf-8")).digest()
        import base64

        key = base64.urlsafe_b64encode(derived).decode("ascii")
    return Fernet(key.encode("utf-8") if not key.startswith("gAAAA") else key.encode("utf-8"))


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    f = _get_fernet()
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    f = _get_fernet()
    try:
        return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt secret; check TOKEN_ENCRYPTION_KEY") from exc


def _get_fernet() -> Fernet:
    settings = get_settings()
    key = settings.token_encryption_key.strip()
    if key:
        return Fernet(key.encode("utf-8"))
    # Dev fallback: derive from SECRET_KEY so local boots without Fernet generate
    import base64

    derived = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest())
    return Fernet(derived)


def verify_meta_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Validate X-Hub-Signature-256 from Meta webhooks."""
    settings = get_settings()
    if not signature_header or not settings.meta_app_secret:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected = signature_header.split("=", 1)[1]
    digest = hmac.new(
        settings.meta_app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(digest, expected)


def generate_oauth_state() -> str:
    return secrets.token_urlsafe(32)
