# A-clan Social AI

Multi-brand AI social media management and automation workspace for marketing agencies.

Manages multiple client brands from one dashboard. Agency team only (no client logins). Each brand can connect a Facebook Page and Instagram Professional account. Brand knowledge, conversations, and customer memory are isolated in the database and API — not only in prompts.

## Stack

- **Backend:** Python 3.12, FastAPI, ARQ workers
- **Frontend:** React 18, Vite, TypeScript
- **Database:** PostgreSQL 16 + pgvector
- **Queue:** Redis
- **AI:** Provider adapter (default Groq free tier; switchable to xAI/Grok or any OpenAI-compatible API)
- **Meta:** One Facebook/Meta developer app for the agency

## Hosted demo

- **$0 budget (recommended):** **[docs/FREE_HOSTING.md](docs/FREE_HOSTING.md)** — Oracle Cloud Always Free VM + Docker + Postgres + Caddy HTTPS. No paid plan; read charge-avoidance checklist first.
- **Paid option (~$5/mo):** **[docs/RAILWAY_DEPLOY.md](docs/RAILWAY_DEPLOY.md)** — only if you explicitly approve spend.

Production Docker image serves API + built UI together (`Dockerfile`, `docker-compose.free.yml`).

## Quick start (Docker)

```bash
cp .env.example .env
# Edit .env — at minimum set SECRET_KEY, ADMIN_PASSWORD, and generate TOKEN_ENCRYPTION_KEY:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

docker compose up --build
```

- Frontend: http://localhost:5173  
- API docs: http://localhost:8000/docs  
- Health: http://localhost:8000/health  

Sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env` (defaults in `.env.example`).

## Local development (without full Compose for app)

```bash
# Infra only
docker compose up -d db redis

# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env   # if needed
uvicorn app.main:app --reload --port 8000

# Worker (separate terminal)
arq app.workers.settings.WorkerSettings

# Frontend
cd frontend
npm install
npm run dev
```

## First-run onboarding (no Meta / AI keys required)

1. Sign in as admin (`ADMIN_EMAIL` / `ADMIN_PASSWORD`).
2. On first boot (dev), three fictional **[DEMO]** brands are seeded automatically:
   - Harbor Roast Coffee, Northline Fitness, Lumen Skin Co
   - Each has knowledge, conversations, escalations, and simulated social accounts
3. Explore **Overview**, **Unified Inbox**, **Escalations**, brand workspaces — fully testable offline.
4. AI defaults to the **demo adapter** (`AI_PROVIDER=demo`) so replies work without `AI_API_KEY`.
5. When ready for live Meta: follow **Settings → Meta setup** (click-by-click). Create a *real* brand (not demo) to Connect with Meta.
6. **Settings → Demo data → Remove all demo brands** safely deletes only `is_demo` brands. Real clients are untouched.

Empty brand list + add-brand still works if you remove demos or set `SEED_DEMO_DATA=false`.

## Configuration

See `.env.example` for all variables. Important ones:

| Variable | Purpose |
|----------|---------|
| `SECRET_KEY` | Session signing / crypto fallback |
| `TOKEN_ENCRYPTION_KEY` | Fernet key for Meta tokens at rest |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Bootstrap admin (created if none exists) |
| `DATABASE_URL` | Async Postgres URL |
| `REDIS_URL` | ARQ worker queue |
| `AI_PROVIDER` / `AI_API_KEY` / `AI_MODEL` | Default `demo` (no key); set `groq` + key for live AI |
| `AI_FALLBACK_PROVIDER` / `GEMINI_API_KEY` / `GEMINI_MODEL` | Optional free-tier Gemini backup (`gemini`); see `docs/GEMINI_SETUP.md` |

Customer journey (non-technical): [docs/WORKFLOW.md](docs/WORKFLOW.md) and in-app **Workflow** page.
| `SEED_DEMO_DATA` | Seed fictional `[DEMO]` brands on boot (dev) |
| `META_APP_ID` / `META_APP_SECRET` | Meta developer app |
| `META_REDIRECT_URI` | Must match Meta app settings |
| `META_WEBHOOK_VERIFY_TOKEN` | Webhook verification |
| `SMTP_*` | Escalation emails (console fallback if unset) |

## Meta Developer App — click-by-click

You must complete these steps in Meta’s UI (this app cannot create your Meta app for you):

1. Go to [https://developers.facebook.com/apps](https://developers.facebook.com/apps) and sign in.
2. Click **Create App** → choose **Business** (or Other → Business) → continue.
3. Name the app (e.g. `A-clan Social AI`) → create.
4. In the app dashboard, add products: **Facebook Login for Business** (or Facebook Login) and **Webhooks**; ensure **Messenger** and Instagram messaging permissions are available for your use case.
5. **App settings → Basic:** copy **App ID** and **App Secret** into `.env` as `META_APP_ID` and `META_APP_SECRET`.
6. **Facebook Login → Settings:** add Valid OAuth Redirect URI exactly:
   - Local: `http://localhost:8000/api/meta/oauth/callback`
   - Production: `https://YOUR_DOMAIN/api/meta/oauth/callback`
7. **Webhooks:** callback URL `https://YOUR_DOMAIN/api/meta/webhook` (needs a public HTTPS URL; use a tunnel like Cloudflare Tunnel or ngrok for local tests). Verify token = `META_WEBHOOK_VERIFY_TOKEN`.
8. Subscribe the Page to webhook fields: `messages`, `messaging_postbacks`, `feed` / comments as required for your permissions.
9. Request / grant permissions listed in `META_OAUTH_SCOPES` (App Review may be required for live mode outside Development/test users).
10. Restart API/worker after updating `.env`.

Until App ID/Secret are set, the UI still works; Connect with Meta returns a clear configuration error.

## AI provider

Default: Groq (`AI_PROVIDER=groq`). Get a free API key at [https://console.groq.com](https://console.groq.com) and set `AI_API_KEY`.

To switch to xAI/Grok later:

```env
AI_PROVIDER=xai
AI_API_KEY=...
AI_MODEL=grok-2-latest
```

Or any OpenAI-compatible endpoint:

```env
AI_PROVIDER=openai_compatible
AI_BASE_URL=https://your-endpoint/v1
AI_API_KEY=...
AI_MODEL=...
```

If the model is uncertain or confidence is below `AI_CONFIDENCE_THRESHOLD`, the system sends the brand holding message, creates an escalation, and does **not** fabricate a reply.

## Security notes

- Passwords: bcrypt
- Sessions: HTTP-only cookies; token hashes stored server-side
- Meta tokens: Fernet-encrypted at rest; never sent to the frontend
- Webhooks: `X-Hub-Signature-256` validated when `META_APP_SECRET` is set
- Brand isolation: every brand-owned query filters by `brand_id`
- Emergency global automation shutdown: **Settings** only
- Comment moderation: **hide** spam/abuse — never delete

## Capacity

Designed for ~200–300 DMs/brand/day × ~6 brands: webhooks enqueue work; ARQ workers process after a grouping window (~45s default) targeting safe replies within ~1 minute when automation is on.

## Tests

```bash
cd backend
# Requires Postgres with pgvector (Compose db) and a test database:
docker compose exec db psql -U agency -c "CREATE DATABASE agency_social_test;"
pytest -q
```

Includes brand isolation proofs (knowledge cannot be read cross-brand).

## Backup design

1. **Postgres:** nightly `pg_dump` (or managed backup) of `agency_social`; retain ≥7 days.
2. **Uploads:** backup `UPLOAD_DIR` / Docker `uploads` volume with the DB snapshot.
3. **Secrets:** back up `.env` / secret store separately — never commit them.
4. **Restore:** stop API/worker → restore DB + uploads → start services → verify `/health` and login.

## Deployment (free / low-cost)

Honest path:

1. **Oracle Cloud Always Free** (or any small VPS): 1 VM, Docker Compose, persistent block volume for Postgres + uploads.
2. Put **Caddy** or Nginx in front for HTTPS (Let’s Encrypt).
3. Point DNS A record to the VM; set `APP_BASE_URL`, `FRONTEND_URL`, `META_REDIRECT_URI`, webhook URL to HTTPS.
4. Set `SESSION_SECURE_COOKIE=true`, strong `SECRET_KEY` + `TOKEN_ENCRYPTION_KEY`, and production `ADMIN_PASSWORD`.
5. SMTP: any affordable provider (Resend, SES, Mailgun, or your domain SMTP).

### Free-tier limits (expect these)

| Service | Typical free limit | Upgrade when… |
|---------|-------------------|---------------|
| Groq | Rate/day token caps | Replies queue or 429s |
| Meta | Dev mode / App Review | Serving non-test users |
| Oracle Always Free | CPU/RAM/storage caps | Need HA or larger DB |
| SMTP free tiers | Daily send caps | Escalation volume grows |

## Project layout

```
backend/     FastAPI + workers + tests
frontend/    Vite React TypeScript SPA
docker-compose.yml
.env.example
```

## License

Proprietary — internal agency use unless otherwise stated.
