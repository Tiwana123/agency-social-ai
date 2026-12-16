from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "A-clan Social AI"
    app_env: Literal["development", "staging", "production"] = "development"
    app_debug: bool = True
    app_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:5173"
    # Directory of Vite production build (served by FastAPI when present)
    frontend_dist: str = "../frontend/dist"
    secret_key: str = Field(default="dev-secret-change-me")
    token_encryption_key: str = Field(default="")

    admin_email: str = "admin@example.com"
    admin_password: str = "change-me-strong-password"

    database_url: str = "postgresql+asyncpg://agency:agency@localhost:5432/agency_social"
    database_url_sync: str = "postgresql://agency:agency@localhost:5432/agency_social"
    redis_url: str = "redis://localhost:6379/0"

    session_cookie_name: str = "agency_session"
    session_ttl_hours: int = 168
    session_secure_cookie: bool = False

    # Primary provider: demo | groq | gemini | xai | openai_compatible
    ai_provider: Literal["groq", "gemini", "xai", "openai_compatible", "demo"] = "demo"
    ai_api_key: str = ""
    # Groq free-tier chat model (override via AI_MODEL; list via GET /openai/v1/models)
    ai_model: str = "openai/gpt-oss-20b"
    ai_base_url: str = ""
    # Optional free-tier Gemini backup (GEMINI_API_KEY). Never enables paid billing.
    # Set AI_FALLBACK_PROVIDER=gemini to try Gemini when Groq is rate-limited/unavailable.
    # Set AI_PROVIDER=gemini to use Gemini as the primary provider.
    ai_fallback_provider: Literal["none", "gemini"] = "gemini"
    gemini_api_key: str = ""
    # Free-tier Gemini model (override via GEMINI_MODEL). No auto-upgrade / paid tier.
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    ai_confidence_threshold: float = 0.65
    ai_grouping_window_seconds: int = 45
    # Free-tier protection (local caps — never auto-upgrade or bill).
    # Groq Free Plan for openai/gpt-oss-20b is ~10 RPM / 100 RPD / 8K TPM —
    # keep the local RPM cap under the provider RPM so we fail closed before 429 storms.
    ai_timeout_seconds: float = 45.0
    ai_max_requests_per_minute: int = 8
    # When true (default in non-production), seed fictional demo brands on boot if none exist
    seed_demo_data: bool = True
    # Seed De Rien Skincare as the primary real-brand POC (Meta still simulated until connected)
    seed_derien_poc: bool = True

    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_api_version: str = "v21.0"
    meta_redirect_uri: str = "http://localhost:8000/api/meta/oauth/callback"
    # Empty by default — set a long random value before exposing Meta webhooks
    meta_webhook_verify_token: str = ""
    # When true (behind a trusted reverse proxy), honor first X-Forwarded-For hop
    trust_x_forwarded_for: bool = False
    # Comma-separated hostnames for TrustedHostMiddleware (production)
    trusted_hosts: str = "localhost,127.0.0.1"
    meta_oauth_scopes: str = (
        "pages_show_list,pages_messaging,pages_manage_metadata,"
        "pages_read_engagement,pages_manage_engagement,"
        "instagram_basic,instagram_manage_messages,instagram_manage_comments,"
        "business_management"
    )

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@example.com"
    smtp_tls: bool = True
    escalation_notify_email: str = "admin@example.com"

    auth_rate_limit_per_minute: int = 10
    api_rate_limit_per_minute: int = 120
    # Prefer Redis for rate limits when available; falls back to in-memory
    rate_limit_use_redis: bool = True

    global_automation_enabled: bool = True

    upload_dir: str = "./uploads"
    max_upload_mb: int = 25
    # ClamAV path; empty disables scanner (production should set / require)
    clamav_scan_enabled: bool = True
    clamav_clamscan_path: str = "clamscan"
    # When true, uploads fail if ClamAV is unavailable (recommended for production)
    clamav_fail_closed: bool = False

    # Admin MFA: when true, admins must enable TOTP before production use is complete
    mfa_required: bool = False
    mfa_issuer: str = "A-clan Social AI"
    # Ops / Grok Bot assistant token (gitignored .env only). Empty disables token auth.
    ops_api_token: str = ""

    @field_validator("ai_confidence_threshold")
    @classmethod
    def clamp_threshold(cls, v: float) -> float:
        return max(0.0, min(1.0, v))

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def meta_scopes_list(self) -> list[str]:
        return [s.strip() for s in self.meta_oauth_scopes.split(",") if s.strip()]

    @property
    def cors_origins(self) -> list[str]:
        origins = [self.frontend_url, self.app_base_url]
        # Dedupe while preserving order
        seen: set[str] = set()
        out: list[str] = []
        for o in origins:
            if o and o not in seen:
                seen.add(o)
                out.append(o)
        return out

    @property
    def trusted_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
