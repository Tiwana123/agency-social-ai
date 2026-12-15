# Free ($0) hosting for A-clan Social AI demo

**Budget rule:** no paid plans, no trials that auto-convert to paid, no resources that bill by accident.

This guide evaluates options, then walks through the **recommended** path: **Oracle Cloud Always Free** (one VM + Docker + Postgres + Caddy HTTPS).

**Nothing here is deployed for you automatically.** You create the Oracle account and VM yourself. The agent will not create paid cloud resources without your explicit approval.

Official Always Free reference (verify before you click Create):  
https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm

---

## STOP — credit / debit card (read before signup)

Oracle’s Free Tier FAQ states that **most new users must provide a credit or debit card** for identity verification. Oracle may place a **temporary authorization hold** (not a charge) that banks usually release in a few days. Oracle says you are **not charged unless you upgrade** to a paid account — but:

| Your rule | Verdict |
|-----------|---------|
| No credit card if avoidable | **Card is usually not avoidable** for ordinary new signups |
| Exceptions | Some Oracle Academy / CloudWorld / sales-assisted flows may skip the card — uncommon |
| Automatic upgrade to paid? | **No** — you must explicitly upgrade; trial credits expire without auto-billing *if you stay Always Free* |
| Risk of accidental charges after card on file | **Yes, if you create non–Always Free resources** or exceed free limits (e.g. outbound transfer) |

**If your requirement is “no payment card at all,” stop here.** Do not create an Oracle account. Use Cursor **Try Live** for internal review instead, or wait until a zero-card path is available to you.

**If you can accept a card for verification only,** continue — but never click **Upgrade**, **Pay as You Go**, or create shapes without the **Always Free-eligible** label.

---

## Was this guide tested on the real app?

| Layer | Tested? |
|-------|---------|
| App login, demo brands, inbox, SPA build, `docker-compose.free.yml` design, root `Dockerfile` build on this agent VM | **Yes** (local Linux/x86) |
| Full Oracle Console signup → Always Free VM → public HTTPS for this repo | **No** — not executed against a live Oracle tenancy from this agent |
| Dockerfile on **ARM (Ampere A1)** | **Not verified in CI**; official `python`/`node` images support arm64, but first Oracle boot should confirm `docker compose ... up --build` |

Treat Parts 1–6 as an **eligibility-checked runbook**, not a completed production deploy.

---

## Always Free eligibility audit (resources in this guide)

Sources: Oracle “Always Free Resources” docs (home region only).

| Resource in this guide | Always Free? | Limits / notes | Can it incur charges? |
|------------------------|--------------|----------------|------------------------|
| **Compute** `VM.Standard.A1.Flex` 1 OCPU / 6 GB | **Yes**, if labeled Always Free-eligible | Tenancy total Ampere free = **2 OCPU + 12 GB** (not 4/24). 1×6 uses half. | **Yes** if you pick a non-free shape, resize above free caps, or create extra A1 VMs past 2 OCPU / 12 GB |
| **Compute** AMD `VM.Standard.E2.1.Micro` | Yes (up to 2) | **1 GB RAM** — too small for this app; **do not use** | Paid if you use other AMD shapes |
| **Boot volume** (default ~50 GB) | **Yes** (counts toward 200 GB) | Min ~47–50 GB; home region only | **Yes** if boot/data volumes exceed **200 GB** total or are outside home region |
| **Extra Block Volume** | Not required by this guide | Would also count toward 200 GB | Over 200 GB → **paid** |
| **OCI Block Volume backups** | Up to **5** free | Guide uses `pg_dump` files on disk instead | 6th OCI backup → fails or paid depending on account state — avoid |
| **VCN / subnet / IGW / security lists** | **Yes** (within free networking) | Needed for public access | Misconfigured paid networking products → risk |
| **Ephemeral public IPv4** on instance VNIC | **Yes** (typical free instance) | One public IP per VNIC in free model | Extra reserved IPs / wrong product → possible charge |
| **Outbound data transfer** | Free up to about **10 TB/month** (Free Tier networking) | Demo traffic is tiny | **Abuse / large egress above free allowance can bill** |
| **Inbound data transfer** | Free | Image pulls count as inbound | Low risk |
| **Flexible Load Balancer** | Optional Always Free 10 Mbps exists | **This guide does not use it** (Caddy on VM) | Creating LB with bandwidth **above** free max → **paid** |
| **Autonomous DB / HeatWave / NoSQL** | Always Free variants exist | **Do not create** — we use Postgres in Docker | Easy to confuse with paid DB SKUs |
| **Object Storage** | 20 GB Always Free | Not required | Over limit after trial end can delete data; stay unused |
| **Caddy + Let’s Encrypt** | Not an Oracle billable product | Free certificates | None from Oracle |
| **DuckDNS / your DNS** | External | Free tiers vary | Not Oracle |
| **Redis** | N/A | **Skipped** | — |

### Idle VM reclamation (not a charge, but service loss)

Oracle may **reclaim idle Always Free compute** if over 7 days CPU/network/memory stay very low. Keep light periodic use or accept the risk of deletion.

### Trial credits vs Always Free

Signup often includes a **Free Trial** (credits) **plus** Always Free. Trial ending does **not** automatically convert you to paid if you never upgrade — but any resource **above** Always Free limits can be **disabled/deleted**. Stay inside Always Free sizes from day one.

---

## Safe resource set for this demo (only create these)

1. One VCN (wizard default) in **home region**
2. One **Ubuntu** image marked Always Free–compatible
3. One **VM.Standard.A1.Flex** with **≤ 2 OCPU and ≤ 12 GB** total (recommend **1 OCPU / 6 GB**), Always Free-eligible
4. Default boot volume only (do not attach extra large volumes)
5. One ephemeral public IP on that instance
6. Ingress rules: 22 (optional), 80, 443
7. Software on the VM: Docker, Compose, Caddy (not Oracle marketplace paid listings)

**Do not create:** Autonomous Database, HeatWave, GPU, Flex LB above 10 Mbps, extra VCNs/IPs beyond need, Object Storage dumps, paid monitoring packs.

### Charge-avoidance checklist

- Before every Create: UI shows **Always Free-eligible**
- Never click **Upgrade** / **Pay as You Go**
- Billing → **Cost Analysis** = **$0.00**
- Budget alert at **$1**
- After trial email: confirm only Always Free resources remain

---

## Comparison (honest)

| Option | True $0? | Persistent Postgres | Public HTTPS | Fits FastAPI + React | Main risks / limits |
|--------|----------|---------------------|--------------|----------------------|---------------------|
| **Oracle Cloud Always Free** | Yes, if you stay on Always Free shapes **and** accept card verification | Yes (Postgres in Docker on free boot volume) | Yes (Caddy + Let’s Encrypt on free public IP) | Yes (Ampere A1 1 OCPU / 6 GB) | **Card usually required**; capacity shortages; idle reclaim; egress overage edge case |
| Cursor Cloud Agent **Try Live** | $0 while the agent VM runs | Ephemeral / not for team URL | Desktop session, not a stable public site | Dev only | Not a shared production URL |
| Railway / Render / Fly Hobby | **No** | Varies | Yes | Yes | **Out of budget** |

**Recommendation if card-for-verification is acceptable:** Always Free Ampere A1 + `docker-compose.free.yml`. Skip Redis. Skip Railway. Skip Oracle managed DB.

---

## Oracle Always Free — corrected caps (this guide)

- Ampere A1: **2 OCPU + 12 GB RAM total** per Always Free tenancy (official docs). Demo VM: **1 OCPU / 6 GB**.
- Block storage: **200 GB** total (boot + data) in home region.
- Volume backups: **5** OCI backups max (prefer `pg_dump` on disk).
- Public IP: ephemeral on free VNIC; do not shop for paid reserved IP products.
- Outbound transfer: free within Free Tier allowance (~**10 TB**/mo); keep demo private to avoid surprises.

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
5. Identity verification: **most users are asked for a credit/debit card.** If your policy is no card at all, **stop and do not continue.** If you proceed, use the card for verification only — **do not** upgrade to a paid plan.
6. Wait for the welcome email / console access: https://cloud.oracle.com

**Stop if** Oracle forces Pay as You Go, or only offers paths that require spending. Always Free resources remain free after a trial only if you never upgrade and stay within Always Free caps.

---

## Part 2 — Create an Always Free Ampere VM

1. Console → **≡ menu** → **Compute** → **Instances** → **Create instance**.
2. **Name:** `aclan-social-demo`
3. **Placement:** leave default AD.
4. **Image:** **Canonical Ubuntu 22.04** (or 24.04) — click **Change image** → Ubuntu → select latest.
5. **Shape:** click **Change shape**:
   - Series: **Ampere**
   - Shape: **VM.Standard.A1.Flex**
   - OCPUs: **1** (tenancy max free Ampere = **2** OCPUs total)
   - Memory: **6 GB** (tenancy max free Ampere = **12 GB** total)
   - Confirm the UI shows **Always Free-eligible** — if the label is missing, **cancel**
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
