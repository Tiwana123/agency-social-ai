"""Refuse insecure production boots. Safe to call in all environments."""

from __future__ import annotations

import logging
import re

from app.core.config import Settings

logger = logging.getLogger(__name__)

_WEAK_SECRETS = {
    "dev-secret-change-me",
    "change-me",
    "change-me-strong-password",
    "change-me-webhook-verify-token",
    "secret",
    "password",
    "admin",
}


def _is_weak(value: str) -> bool:
    v = (value or "").strip()
    if not v:
        return True
    if v.lower() in _WEAK_SECRETS:
        return True
    if len(v) < 16:
        return True
    return False


def validate_password_strength(password: str) -> None:
    """Raise ValueError if password is too weak for admin accounts."""
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    if len(password) > 128:
        raise ValueError("Password too long")
    classes = 0
    if re.search(r"[a-z]", password):
        classes += 1
    if re.search(r"[A-Z]", password):
        classes += 1
    if re.search(r"\d", password):
        classes += 1
    if re.search(r"[^\w\s]", password):
        classes += 1
    if classes < 3:
        raise ValueError(
            "Password must include at least 3 of: lowercase, uppercase, digit, symbol"
        )
    if password.lower() in _WEAK_SECRETS or password.lower() in {
        "password123",
        "admin123456",
        "changeme123!",
    }:
        raise ValueError("Password is too common")


def assert_secure_production_config(settings: Settings) -> None:
    """Hard-fail production startups that use defaults or missing encryption."""
    if not settings.is_production:
        if not settings.token_encryption_key.strip():
            logger.warning(
                "TOKEN_ENCRYPTION_KEY unset — Meta tokens use SECRET_KEY derivation (dev only)"
            )
        return

    errors: list[str] = []
    if settings.app_debug:
        errors.append("APP_DEBUG must be false in production")
    if _is_weak(settings.secret_key):
        errors.append("SECRET_KEY is missing, short, or a known default")
    if not settings.token_encryption_key.strip():
        errors.append("TOKEN_ENCRYPTION_KEY is required in production (Fernet key)")
    else:
        # Fernet keys are 44-char url-safe base64
        key = settings.token_encryption_key.strip()
        if len(key) < 32:
            errors.append("TOKEN_ENCRYPTION_KEY looks invalid (too short)")
    if _is_weak(settings.admin_password):
        errors.append("ADMIN_PASSWORD is missing, short, or a known default")
    else:
        try:
            validate_password_strength(settings.admin_password)
        except ValueError as exc:
            errors.append(f"ADMIN_PASSWORD: {exc}")
    verify = (settings.meta_webhook_verify_token or "").strip()
    if verify and _is_weak(verify):
        errors.append("META_WEBHOOK_VERIFY_TOKEN is a known default or too short")
    if not settings.session_secure_cookie and not settings.is_production:
        pass
    # Always require Secure cookies conceptually — is_production already forces Secure in auth

    if errors:
        msg = "Refusing to start in production with insecure configuration: " + "; ".join(errors)
        logger.error(msg)
        raise RuntimeError(msg)
