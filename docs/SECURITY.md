# A-clan Social AI — security guide

This document covers configuration, rotation, and what is (and is not) verified at code level.

## Secrets (never commit)

Keep all secrets in gitignored `.env` or a host secrets manager:

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Sessions / app crypto basing |
| `TOKEN_ENCRYPTION_KEY` | Fernet for Meta tokens (required in production) |
| `ADMIN_PASSWORD` | First-boot admin only |
| `AI_API_KEY` / `GEMINI_API_KEY` | Provider keys |
| `META_APP_SECRET` / `META_WEBHOOK_VERIFY_TOKEN` | Meta |
| `OPS_API_TOKEN` | Grok Bot ops API |
| `DATABASE_URL*` / `SMTP_PASSWORD` | Infra |

Generate Fernet key:

```bash
python scripts/generate_fernet_key.py
```

### Rotation

1. **AI keys:** create new key in Groq/Google console → update `.env` → restart API + worker → revoke old key.  
2. **Meta app secret:** rotate in Meta developer console → update `.env` → restart → reconnect brands if tokens fail.  
3. **TOKEN_ENCRYPTION_KEY:** rotating invalidates encrypted Meta tokens — reconnect Social Accounts after rotate. Prefer dual-key migration only with a planned maintenance window.  
4. **SECRET_KEY:** invalidates cookie sessions (tokens are hashed independently); force re-login.  
5. **OPS_API_TOKEN:** generate new random string → update Bot config → restart.  
6. **Admin password:** Settings → change password (revokes all sessions).

## Production boot gates

When `APP_ENV=production` the API **refuses to start** if:

- `SECRET_KEY` / `ADMIN_PASSWORD` are short or known defaults  
- `TOKEN_ENCRYPTION_KEY` is missing  
- `APP_DEBUG=true`

Also: OpenAPI `/docs` disabled; Secure cookies; HSTS header; TrustedHost; demo seed disabled.

## Brand isolation

Backend helpers in `app/db/brand_scope.py` scope knowledge and owned entities. Cross-brand knowledge fetch returns 404. Customer AI retrieval filters `brand_id` + approved knowledge only.

## Meta webhooks

`POST /api/meta/webhook` **always** requires `META_APP_SECRET` and a valid `X-Hub-Signature-256`. Unsigned or unconfigured → reject.

## Website extraction (SSRF)

URL extract/discovery blocks localhost, private IPs, link-local/metadata hosts, and non-http(s) schemes. Redirects are re-validated.

## Backups

```bash
./scripts/backup-db.sh
# Restore (destroys target DB contents — confirm first):
# gunzip -c backups/agency_social_TIMESTAMP.sql.gz | psql "$DATABASE_URL_SYNC"
```

See `scripts/restore-db-test.sh` for a non-destructive restore drill into a throwaway database.

## MFA (TOTP)

1. Sign in → Settings → **Multi-factor authentication** → Start MFA setup.  
2. Scan `otpauth` URI / enter secret in an authenticator app.  
3. Confirm with a 6-digit code (`POST /api/auth/mfa/enable`).  
4. Later logins require password then MFA code.  
5. Set `MFA_REQUIRED=true` before production so admins are prompted to enroll.

## Malware scanning (uploads)

- ClamAV (`clamscan`) when installed + definitions updated (`freshclam`).  
- Always runs content heuristics (blocks PE/ELF/script-like payloads).  
- Production: set `CLAMAV_FAIL_CLOSED=true` so uploads refuse if ClamAV is down.  
- Interim without ClamAV: heuristics + strict type allowlist only (pdf/txt/md/csv).

## Meta Page uniqueness

Global unique constraint on `(platform, external_id)` prevents the same Meta Page/IG account from belonging to two brands. Webhook resolution refuses ambiguous multi-brand page_id matches.

## What this does **not** claim

- Not a substitute for external penetration testing  
- Not proof of host/network/firewall hardening  
- HTTPS termination is the reverse-proxy/host responsibility — verify after deploy  
- ClamAV is signature-based AV, not a guarantee against novel malware  
