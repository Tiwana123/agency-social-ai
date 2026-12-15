# Cloudflare Quick Tunnel (free temporary HTTPS)

Share your **local** A-clan Social AI demo with colleagues over a temporary `*.trycloudflare.com` HTTPS URL. **No paid hosting, no credit card, no trial.**

This is not permanent hosting. The link dies when you stop `cloudflared` or close the laptop.

Official docs: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/

---

## What to expose (and what not to)

| Service | Local port | Tunnel? |
|---------|------------|---------|
| **App (FastAPI + built React SPA)** | **8000** | **Yes — only this** |
| Vite dev server | 5173 | Optional alternate; prefer 8000 |
| Postgres | 5432 | **Never** |
| Redis | 6379 | **Never** |
| `.env`, secrets, API keys | files on disk | **Never** (not served by the app) |

Port **8000** already serves the UI and `/api/*` from one origin (when `FRONTEND_DIST` points at `frontend/dist`). That keeps login cookies and API calls same-origin through the tunnel.

Admin login stays enabled. Unauthenticated `/api/*` returns **401**.

---

## Email allowlist?

**Quick Tunnels do not support restricting by colleague email.** Anyone with the URL can reach the login page (they still need your admin password).

Free optional upgrade (still $0, needs a free Cloudflare account): create a **named tunnel** + **Cloudflare Zero Trust Access** policy with an email allowlist / one-time PIN. That is outside Quick Tunnel; see Cloudflare Zero Trust “Access” docs. Quick Tunnel alone = temporary public URL + app login only.

---

## Prerequisites on the machine that runs the app

1. Postgres + app already running locally (this repo).
2. Frontend production build present at `frontend/dist` (or run Vite on 5173 and tunnel that instead).
3. Backend listening on `http://127.0.0.1:8000`.

### Start the app (from the repo root)

**Terminal A — API + SPA (recommended for tunneling):**

```bash
cd /path/to/agency-social-ai
# Ensure frontend/dist exists:
cd frontend && npm ci && npm run build && cd ..
cd backend
source .venv/bin/activate   # or: .venv\Scripts\activate on Windows
# From repo root .env — FRONTEND_DIST must point at the build:
export FRONTEND_DIST="$(pwd)/../frontend/dist"
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Verify locally before tunneling:

```bash
curl -s http://127.0.0.1:8000/health
# Expect: {"status":"ok","app":"A-clan Social AI"}
```

Bind with `--host 127.0.0.1` so only the tunnel (and your machine) can reach the app — not the open LAN.

---

## Install `cloudflared` on your computer

### macOS (Homebrew)

```bash
brew install cloudflared
cloudflared --version
```

### Windows (winget)

```powershell
winget install --id Cloudflare.cloudflared
cloudflared --version
```

### Windows (manual)

1. Download the Windows amd64 release from: https://github.com/cloudflare/cloudflared/releases
2. Put `cloudflared.exe` on your PATH, or run it by full path.

### Linux (Debian/Ubuntu)

```bash
curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o cloudflared
chmod +x cloudflared
sudo mv cloudflared /usr/local/bin/cloudflared
cloudflared --version
```

No Cloudflare account is required for Quick Tunnel.

---

## Generate a temporary public HTTPS link

**On the same computer where port 8000 is serving the app**, open a **new terminal** and run:

```bash
cloudflared tunnel --url http://127.0.0.1:8000
```

Leave this process running. In the output, look for:

```text
Your quick Tunnel has been created! Visit it at:
https://<random-words>.trycloudflare.com
```

Share **that HTTPS URL** with colleagues. They open it in a browser, then sign in with your admin email/password from `.env` (`ADMIN_EMAIL` / `ADMIN_PASSWORD`).

### Quick checks (on your machine, using the printed URL)

```bash
URL="https://<random-words>.trycloudflare.com"
curl -s "$URL/health"
curl -s -o /dev/null -w "%{http_code}\n" "$URL/"
```

---

## Restart later / get a new link

1. Stop the old tunnel: press `Ctrl+C` in the `cloudflared` terminal (or close that terminal).
2. Confirm the app is still up: `curl -s http://127.0.0.1:8000/health`
3. Start again:

```bash
cloudflared tunnel --url http://127.0.0.1:8000
```

4. Copy the **new** `https://….trycloudflare.com` URL and share it. Old links stop working.

Optional helper (repo root):

```bash
./scripts/start-quick-tunnel.sh
```

---

## Security checklist

- Tunnel **only** `127.0.0.1:8000` — never `5432`, `6379`, or the whole machine.
- Keep **admin authentication** on; do not disable login for demos.
- Do not commit or paste `.env`, `SECRET_KEY`, or `TOKEN_ENCRYPTION_KEY` into chat or the tunnel URL.
- Prefer a strong `ADMIN_PASSWORD` before sharing the link.
- Quick Tunnel URLs are guessable only if leaked; treat the link like a temporary invite.
- Stop `cloudflared` when the demo is over.

---

## Alternate: tunnel Vite (dev) instead

If you prefer hot reload and already run `npm run dev` on **5173** (Vite proxies `/api` → 8000):

```bash
# Terminal: frontend
cd frontend && npm run dev

# Terminal: tunnel Vite (not Postgres)
cloudflared tunnel --url http://127.0.0.1:5173
```

For colleague demos, **port 8000 + production build** is simpler and closer to production.
