#!/usr/bin/env bash
# Run ON an Ubuntu Oracle Always Free VM after Docker is installed.
# Does not create cloud resources. Safe for $0 demos.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Tiwana123/agency-social-ai.git}"
BRANCH="${BRANCH:-cursor/demo-brands-data-db7b}"
APP_DIR="${APP_DIR:-$HOME/agency-social-ai}"

if ! command -v docker >/dev/null; then
  echo "Docker not found. Install Docker first (see docs/FREE_HOSTING.md Part 3)."
  exit 1
fi

if [[ ! -d "$APP_DIR/.git" ]]; then
  git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
git fetch origin
git checkout "$BRANCH"
git pull --ff-only origin "$BRANCH" || true

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env — edit ADMIN_PASSWORD, SECRET_KEY, TOKEN_ENCRYPTION_KEY, APP_BASE_URL before production use."
fi

echo "Building and starting free compose stack..."
sudo docker compose -f docker-compose.free.yml --env-file .env up -d --build
echo "Health:"
curl -s http://127.0.0.1:8000/health || true
echo
echo "Next: put Caddy + DNS in front (docs/FREE_HOSTING.md Part 6)."
