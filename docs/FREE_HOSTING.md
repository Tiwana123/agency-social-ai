# Free ($0) hosting for A-clan Social AI demo

**Budget rule:** no paid plans, no trials that auto-convert to paid, no resources that bill by accident.

This guide evaluates options, then walks through the **recommended** path: **Oracle Cloud Always Free** (one VM + Docker + Postgres + Caddy HTTPS).

**Nothing here is deployed for you automatically.** You create the Oracle account and VM yourself. The agent will not create paid cloud resources without your explicit approval.

---

## Comparison (honest)

| Option | True $0? | Persistent Postgres | Public HTTPS | Fits FastAPI + React | Main risks / limits |
|--------|----------|---------------------|--------------|----------------------|---------------------|
| **Oracle Cloud Always Free** | Yes, if you stay on Always Free shapes | Yes (Postgres in Docker on free block volume) | Yes (Caddy + Let’s Encrypt on free public IP) | Yes (prefer Ampere A1 VM) | Card often required for identity check; capacity “out of host capacity”; easy to create a **paid** shape by mistake |
| Cursor Cloud Agent **Try Live** | $0 while the agent VM runs | Ephemeral / not for team URL | Desktop session, not a stable public site | Dev only | Not a shared production URL; VM can stop |
| Railway / Render / Fly Hobby | **No** (card + paid plan or usage) | Varies | Yes | Yes | **Out of budget** — do not use at $0 |
| Neon free Postgres + static frontend host | Postgres free tier exists | Neon yes; app host often sleeps or is frontend-only | Partial | Backend still needs a free always-on host | Splitting stack; free backend hosts sleep or disappear |
| Google e2-micro free tier | Limited free, billing account | Possible | Possible | Tight on RAM | Billing account; easy to leave free tier |

**Recommendation for your requirements:** Oracle Cloud **Always Free** Ampere A1 VM, single box running Docker Compose (API+UI image + Postgres). Skip Redis (demo works without it). Skip Railway.

---

## Oracle Always Free — what you get (typical)

- Compute: Ampere A1 (ARM) up to **4 OCPU / 24 GB RAM** shared across free instances — for this demo use **1 OCPU / 6 GB RAM** (comfortable).
- Alternative: AMD “VM.Standard.E2.1.Micro” (1 GB RAM) — **too small**; avoid for this app.
- Block storage: up to **200 GB** Always Free across volumes.
- Public IP: available on free VNIC (stay within free networking limits).
- **No managed Redis** on Always Free — fine; leave `REDIS_URL` unset.

### Limitations (read these)

1. **Credit card** is often required to verify the account. Always Free should not charge if you only create Always Free resources — but Oracle can charge if you create paid shapes, extra IPs, or leave paid previews running. Watch **Cost Analysis** = $0.
2. **Availability:** “Out of capacity” for Ampere in some regions is common. Try another home region or retry later.
3. **You are the sysadmin:** OS updates, firewall, backups are your job.
4. **ARM (aarch64):** our root `Dockerfile` works on ARM (python/node official images support it).
5. **Email / Meta / live AI** still optional; demo mode needs no paid APIs.
6. **Account suspension** if unused or if policy checks fail — check Oracle’s Always Free terms.

### Charge-avoidance checklist (do this every time)

- Only create compute shape marked **Always Free-eligible**.
- Do **not** enable Oracle Autonomous Database paid tiers, HeatWave, GPU, or Load Balancer Flexible beyond free entitlement unless you confirm Always Free.
- Do **not** create extra public IPs beyond the free allowance.
- In **Billing → Cost Analysis**, confirm spend is **0**.
- Set a budget alert at **$1** (oracle.com → Billing → Budgets) so you get emailed before any surprise.

---

## Architecture (demo, $0)

```
Internet (HTTPS)
    → Caddy (Let’s Encrypt) on VM :443
        → Docker: web (FastAPI + built React) :8000
        → Docker: Postgres (persistent volume)
```

- Admin login protects the app (session cookie).
- `SEED_DEMO_DATA=true`, `AI_PROVIDER=demo`, Meta unset.
- Demo brands stay `is_demo=true` (removable later without touching real brands).

---

## Part 1 — Create Oracle Always Free account

1. Open https://www.oracle.com/cloud/free/ in your browser.
2. Click **Start for free** / **Sign up**.
3. Enter email, country/region, and create a Cloud Account name (remember it).
4. Choose a **Home Region** carefully (cannot change later). Prefer a region where Ampere capacity is usually available (e.g. a major region near you).
5. Complete identity verification. If asked for a **credit card**, that is for verification; **do not** upgrade to a paid plan. Prefer “Always Free” only.
6. Wait for the welcome email / console access: https://cloud.oracle.com

**Stop if Oracle only offers a paid trial that forces paid conversion.** Use another home region signup or wait — do not accept paid-only paths for this budget.

---

## Part 2 — Create an Always Free Ampere VM

1. Console → **≡ menu** → **Compute** → **Instances** → **Create instance**.
2. **Name:** `aclan-social-demo`
3. **Placement:** leave default AD.
4. **Image:** **Canonical Ubuntu 22.04** (or 24.04) — click **Change image** → Ubuntu → select latest.
5. **Shape:** click **Change shape**:
   - Series: **Ampere**
   - Shape: **VM.Standard.A1.Flex**
   - OCPUs: **1**
   - Memory: **6 GB** (or 8 if free capacity allows)
   - Confirm the UI shows **Always Free-eligible**
6. **Networking:**
   - Create new VCN if needed (wizard default is fine).
   - Assign a **public IPv4 address** (Yes).
7. **SSH keys:** upload your public key, or generate and **download the private key** (you need it).  
   Example to create a key on your laptop:
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/oracle_aclan -N ""
   ```
   Paste `~/.ssh/oracle_aclan.pub` into the Oracle form.
8. Click **Create**.
9. Wait until State = **Running**. Copy the **Public IP**.

### Open firewall ports (Oracle + Ubuntu)

**A. Oracle Security List / NSG**

1. Instance → subnet → **Security Lists** (or NSG attached to VNIC).
2. **Add Ingress Rules:**
   - Source CIDR `0.0.0.0/0`, TCP **22** (SSH) — optionally restrict to your IP later.
   - Source `0.0.0.0/0`, TCP **80**
   - Source `0.0.0.0/0`, TCP **443**

**B. On the VM (after SSH):**

```bash
sudo apt-get update
sudo apt-get install -y ufw
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
```

---

## Part 3 — SSH in and install Docker

Replace `YOUR_IP` and key path:

```bash
ssh -i ~/.ssh/oracle_aclan ubuntu@YOUR_IP
```

On the VM:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker ubuntu
# re-login for docker group
exit
```

SSH back in:

```bash
ssh -i ~/.ssh/oracle_aclan ubuntu@YOUR_IP
docker version
```

---

## Part 4 — Clone the app and configure secrets

```bash
cd ~
git clone https://github.com/Tiwana123/agency-social-ai.git
cd agency-social-ai
git checkout cursor/demo-brands-data-db7b   # or main after PR merge
```

Create a **production env file** (never commit it):

```bash
cp .env.example .env
nano .env
```

Set at least:

```env
APP_NAME="A-clan Social AI"
APP_ENV=production
APP_DEBUG=false
APP_BASE_URL=https://YOUR_DOMAIN_OR_IP_SETUP
FRONTEND_URL=https://YOUR_DOMAIN_OR_IP_SETUP
SECRET_KEY=PASTE_LONG_RANDOM
TOKEN_ENCRYPTION_KEY=PASTE_FERNET_KEY
ADMIN_EMAIL=you@yourcompany.com
ADMIN_PASSWORD=STRONG_UNIQUE_PASSWORD
SEED_DEMO_DATA=true
AI_PROVIDER=demo
AI_API_KEY=
META_APP_ID=
META_APP_SECRET=
SESSION_SECURE_COOKIE=true
DATABASE_URL=postgresql+asyncpg://agency:CHANGE_DB_PASSWORD@db:5432/agency_social
DATABASE_URL_SYNC=postgresql://agency:CHANGE_DB_PASSWORD@db:5432/agency_social
REDIS_URL=
FRONTEND_DIST=/app/frontend_dist
UPLOAD_DIR=/app/uploads
GLOBAL_AUTOMATION_ENABLED=true
```

Generate secrets on the VM:

```bash
python3 - <<'PY'
import secrets
print("SECRET_KEY=", secrets.token_urlsafe(48))
PY
sudo docker run --rm python:3.12-slim bash -c 'pip -q install cryptography && python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
```

Use the Fernet output as `TOKEN_ENCRYPTION_KEY`.

---

## Part 5 — Run with free compose file

Use the repo file `docker-compose.free.yml` (Postgres + web only, no Redis, no paid SaaS):

```bash
# Build and start (first build can take several minutes on Ampere)
sudo docker compose -f docker-compose.free.yml --env-file .env up -d --build

# Logs
sudo docker compose -f docker-compose.free.yml logs -f web
```

Check locally on the VM:

```bash
curl -s http://127.0.0.1:8000/health
```

Expect: `{"status":"ok","app":"A-clan Social AI"}`.

---

## Part 6 — Public HTTPS with Caddy (Let’s Encrypt)

You need a **DNS name** pointing at the VM public IP (free options: FreeDNS, DuckDNS, Cloudflare free zone on a domain you own).

### Example with a domain you control

1. In DNS, create **A record**: `demo.yourdomain.com` → `YOUR_IP`.
2. On the VM, install Caddy:

```bash
sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt-get update
sudo apt-get install -y caddy
```

3. Configure reverse proxy:

```bash
sudo tee /etc/caddy/Caddyfile >/dev/null <<'EOF'
demo.yourdomain.com {
    reverse_proxy 127.0.0.1:8000
}
EOF
sudo systemctl reload caddy
```

4. Update `.env` `APP_BASE_URL` and `FRONTEND_URL` to `https://demo.yourdomain.com`, then:

```bash
sudo docker compose -f docker-compose.free.yml --env-file .env up -d
```

5. Open `https://demo.yourdomain.com/health` then the site root → login with `ADMIN_EMAIL` / `ADMIN_PASSWORD`.

**No domain yet?** You can temporarily test via `http://YOUR_IP:8000` after opening port 8000 in the security list — **HTTP only, not ideal for team passwords**. Prefer getting a free DNS name + Caddy HTTPS before sharing with the team.

---

## Part 7 — Team access & security

1. Share **only** the HTTPS URL + admin credentials with authorized people.
2. After first login, change password in **Settings**.
3. Prefer restricting SSH (port 22) ingress to your IP in the Oracle security list.
4. Demo data: **Settings → Demo data → Remove all demo brands** when ready for real clients (does not delete non-demo brands).
5. Backups (free, on the same volume):

```bash
sudo docker compose -f docker-compose.free.yml exec -T db \
  pg_dump -U agency agency_social | gzip > ~/aclan-demo-$(date +%F).sql.gz
```

---

## What I will not do without your approval

- Create Railway / Render / Fly projects that require a paid plan.
- Enable any Oracle resource that is not Always Free-eligible.
- Store your Oracle password or SSH private key in the repo.

When your Always Free VM is up and you want help debugging HTTPS or compose, send the **public hostname** (not secrets) and we can continue.

---

## Quick “still $0?” audit after setup

| Check | Expected |
|-------|----------|
| Oracle Cost Analysis (this month) | **$0.00** |
| Instance shape | Always Free-eligible Ampere A1 |
| Extra paid DBs / load balancers | None |
| App login | Admin password required |
| Meta / AI keys | Empty; demo adapter |
| Redis | Not running |
