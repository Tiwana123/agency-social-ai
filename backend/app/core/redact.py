"""Redact secrets and credential-like strings from logs and client-facing errors."""

from __future__ import annotations

import re

_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?([^\s'\"]+)"),
    re.compile(r"(?i)bearer\s+[a-z0-9\-._~+/]+=*"),
    re.compile(r"gAAAA[A-Za-z0-9_\-]{20,}"),  # Fernet ciphertext
    re.compile(r"(?i)sk-[A-Za-z0-9]{20,}"),
]


def redact_text(value: str, *, max_len: int = 200) -> str:
    text = value or ""
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    if len(text) > max_len:
        text = text[:max_len] + "…"
    return text


def safe_client_error(exc: BaseException, *, fallback: str = "Request failed") -> str:
    """Opaque message for clients; never echo raw exception with secrets."""
    msg = redact_text(str(exc), max_len=120)
    # Prefer generic if looks like infra/SQL
    lowered = msg.lower()
    if any(x in lowered for x in ("password", "secret", "token", "sql", "traceback", "psycopg")):
        return fallback
    return msg or fallback
