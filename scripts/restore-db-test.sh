#!/usr/bin/env bash
# Non-destructive restore drill into a throwaway database.
# Does NOT touch agency_social production/demo data.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi
SRC_URL="${DATABASE_URL_SYNC:-postgresql://agency:agency@localhost:5432/agency_social}"
BACKUP="${1:-}"
if [[ -z "$BACKUP" ]]; then
  BACKUP="$(ls -1t "$ROOT"/backups/agency_social_*.sql.gz 2>/dev/null | head -1 || true)"
fi
if [[ -z "$BACKUP" || ! -f "$BACKUP" ]]; then
  echo "No backup file found. Run scripts/backup-db.sh first." >&2
  exit 1
fi
TEST_DB="agency_social_restore_test"
echo "Restore drill: $BACKUP -> database $TEST_DB"
psql "$SRC_URL" -v ON_ERROR_STOP=1 -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$TEST_DB' AND pid <> pg_backend_pid();" >/dev/null 2>&1 || true
psql "$SRC_URL" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $TEST_DB;"
psql "$SRC_URL" -v ON_ERROR_STOP=1 -c "CREATE DATABASE $TEST_DB OWNER agency;"
# Rewrite URL database name
RESTORE_URL="$(python3 - <<PY
from urllib.parse import urlparse, urlunparse
u = urlparse("$SRC_URL")
print(urlunparse(u._replace(path="/$TEST_DB")))
PY
)"
gunzip -c "$BACKUP" | psql "$RESTORE_URL" -v ON_ERROR_STOP=1 >/dev/null
TABLES="$(psql "$RESTORE_URL" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';")"
echo "OK: restored $TABLES public tables into $TEST_DB"
psql "$SRC_URL" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $TEST_DB;"
echo "Cleanup: dropped $TEST_DB"
echo "Restore drill succeeded."
