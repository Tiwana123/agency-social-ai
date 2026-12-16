#!/usr/bin/env bash
# Logical Postgres backup for A-clan (no paid services).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_DIR:-$ROOT/backups}"
mkdir -p "$OUT_DIR"
# Prefer DATABASE_URL_SYNC from .env if present
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi
URL="${DATABASE_URL_SYNC:-postgresql://agency:agency@localhost:5432/agency_social}"
FILE="$OUT_DIR/agency_social_$STAMP.sql.gz"
echo "Writing $FILE"
pg_dump "$URL" | gzip >"$FILE"
echo "Done. Keep backups off git; backups/ should be gitignored."
