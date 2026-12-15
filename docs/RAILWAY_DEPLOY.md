# Deploy A-clan Social AI on Railway (demo)

> **$0 budget?** Do **not** use this guide. Railway requires a paid Hobby plan (~$5/mo).  
> Use **[FREE_HOSTING.md](./FREE_HOSTING.md)** (Oracle Cloud Always Free) instead.

## Expected cost (read before you create anything)

| Item | Typical cost |
|------|----------------|
| **Railway Hobby plan** | **$5 / month** (includes $5 usage credit) |
| Postgres plugin | Counts against usage (small demo ≈ **$1–3 / mo**) |
| Redis (optional) | Extra ~**$1–2 / mo**; **skip for demo** — app works without Redis |
| Web service (API + UI) | Counts against Hobby credit |
| **Trial** | New accounts sometimes get trial credit — check railway.app pricing |

**Honest estimate for this demo:** about **$5/month** on Hobby if you stay within the included credit; a bit more if Postgres usage exceeds the credit.

Free “always free” hosting without a card is not reliably available on Railway anymore. Alternatives if you want $0: Oracle Always Free VM (more setup) or keep using the Cloud Agent Try Live desktop.

If you accept ~$5/mo, continue below.

---

## What you will create

1. Railway account (GitHub login recommended)
2. New project from this GitHub repo
3. Postgres plugin
4. One web service from the root `Dockerfile`
5. Environment variables (secrets — never commit them)

---

## Click-by-click

### A. Create Railway account

1. Open https://railway.app in your browser.
2. Click **Login**.
3. Choose **Login with GitHub** and authorize Railway.
4. If prompted for a plan, choose **Hobby** ($5/mo) — required for deploying from GitHub after trial limits.

### B. New project from GitHub

1. In Railway dashboard click **New Project**.
2. Choose **Deploy from GitHub repo**.
3. If asked, click **Configure GitHub App** → grant access to `Tiwana123/agency-social-ai` (or your fork).
4. Select repository **agency-social-ai**.
5. Select branch **`cursor/demo-brands-data-db7b`** (or `main` after the PR merges).
6. Railway detects the root `Dockerfile` / `railway.toml` — keep that.

### C. Add Postgres

1. In the project, click **+ New**.
2. Choose **Database** → **Add PostgreSQL**.
3. Wait until it shows **Available**.
4. Open the **Postgres** service → **Variables** tab → copy `DATABASE_URL` (Railway private URL). You usually do **not** paste it manually: use variable references in the next step.

### D. Wire the web service to Postgres

1. Open your **web** service (the one building from the Dockerfile).
2. Go to **Variables** → **Add variable** / **Raw Editor**.
3. Add these (adjust values):

```env
APP_NAME=A-clan Social AI
APP_ENV=production
APP_DEBUG=false
SECRET_KEY=<generate-a-long-random-string>
TOKEN_ENCRYPTION_KEY=<run: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
ADMIN_EMAIL=admin@your-company.com
ADMIN_PASSWORD=<strong-password-you-share-only-with-authorized-teammates>
SEED_DEMO_DATA=true
AI_PROVIDER=demo
AI_API_KEY=
META_APP_ID=
META_APP_SECRET=
SESSION_SECURE_COOKIE=true
SESSION_COOKIE_NAME=aclan_session
GLOBAL_AUTOMATION_ENABLED=true
FRONTEND_DIST=/app/frontend_dist
UPLOAD_DIR=/app/uploads
```

4. For database URLs, use Railway’s **Variable Reference** (recommended):
   - `DATABASE_URL` → reference from Postgres `${{Postgres.DATABASE_URL}}` then change scheme:
     - Railway gives `postgresql://...`
     - Set also:
       - `DATABASE_URL_SYNC` = same as Postgres URL
       - `DATABASE_URL` = same URL but with `postgresql+asyncpg://` instead of `postgresql://`
   - Or add a variable:
     - `DATABASE_URL=postgresql+asyncpg://${{Postgres.PGUSER}}:${{Postgres.PGPASSWORD}}@${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/${{Postgres.PGDATABASE}}`
     - `DATABASE_URL_SYNC=postgresql://${{Postgres.PGUSER}}:${{Postgres.PGPASSWORD}}@${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/${{Postgres.PGDATABASE}}`

5. After the service has a public domain (next step), set:
   - `APP_BASE_URL=https://YOUR-SERVICE.up.railway.app`
   - `FRONTEND_URL=https://YOUR-SERVICE.up.railway.app`
   - `META_REDIRECT_URI=https://YOUR-SERVICE.up.railway.app/api/meta/oauth/callback` (for later)

6. Do **not** add Redis for the demo unless you want it — outbound Meta jobs simply skip enqueue without Redis.

### E. Public HTTPS URL

1. Open the web service → **Settings** → **Networking**.
2. Click **Generate Domain**.
3. Copy the `*.up.railway.app` HTTPS URL.
4. Paste that into `APP_BASE_URL` and `FRONTEND_URL`, then **Redeploy**.

### F. Verify

1. Open `https://YOUR-SERVICE.up.railway.app/health` — expect `{"status":"ok","app":"A-clan Social AI"}`.
2. Open the root URL — login page **A-clan Social AI**.
3. Sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
4. Confirm three `[DEMO]` brands and Unified Inbox filters are readable.
5. Only share that password with authorized teammates. Change it in Settings after first login if needed.

### G. Optional: Railway token for agent-assisted deploys later

1. Railway → account **Settings** → **Tokens** → create token.
2. In Cursor: https://cursor.com/dashboard/apps/security/secrets → add `RAILWAY_TOKEN`.
3. Tell the agent to redeploy — never paste the token into chat.

---

## Security checklist (demo)

- Admin login required for all app routes (session cookie).
- No Meta keys required for demo.
- Demo brands use `is_demo=true`; remove via Settings without touching real brands.
- Never commit `.env` or Railway secrets.
- Use a strong unique `ADMIN_PASSWORD` for the hosted demo.
