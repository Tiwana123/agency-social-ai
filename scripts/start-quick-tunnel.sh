#!/usr/bin/env bash
# Start a Cloudflare Quick Tunnel to the local A-clan Social AI app (port 8000 only).
# Usage (from any directory): ./scripts/start-quick-tunnel.sh
set -euo pipefail

PORT="${TUNNEL_PORT:-8000}"
TARGET="http://127.0.0.1:${PORT}"

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared not found. Install steps: docs/CLOUDFLARE_QUICK_TUNNEL.md" >&2
  exit 1
fi

if ! curl -fsS --max-time 3 "${TARGET}/health" >/dev/null; then
  echo "Nothing healthy at ${TARGET}/health." >&2
  echo "Start the app on port ${PORT} first (FastAPI + frontend/dist)." >&2
  exit 1
fi

echo "Tunneling ${TARGET} only (do not expose Postgres/Redis)."
echo "Press Ctrl+C to stop. A new random trycloudflare.com URL will be printed."
exec cloudflared tunnel --url "${TARGET}" --no-autoupdate
