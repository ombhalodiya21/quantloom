#!/usr/bin/env bash
# Safe SQLite/PostgreSQL restore helper supporting pg_restore and gzipped SQLite snapshots
set -euo pipefail

SNAPSHOT="${1:-}"
if [[ -z "$SNAPSHOT" || ! -f "$SNAPSHOT" ]]; then
  echo "Usage: ./scripts/restore_db.sh ./backups/<snapshot.(pg.dump|sql.gz|db.gz)>"
  exit 1
fi

echo "[SECURITY WARNING] Restored broker credentials require the EXACT MASTER_ENCRYPTION_KEY used at backup time (or comma-separated key ring)."
echo "[SECURITY WARNING] Back up and manage MASTER_ENCRYPTION_KEY separately from database snapshots!"

if [[ -n "${DATABASE_URL:-}" && "${DATABASE_URL}" == postgresql* ]]; then
  PG_URL="${DATABASE_URL/postgresql+asyncpg:\/\//postgresql://}"
  PG_URL="${PG_URL/postgresql+psycopg2:\/\//postgresql://}"
  PG_URL="${PG_URL/postgresql+psycopg:\/\//postgresql://}"
  PG_URL="${PG_URL/postgres:\/\//postgresql://}"

  if [[ "$SNAPSHOT" == *.sql.gz ]]; then
    if ! command -v psql >/dev/null 2>&1; then
      echo "[ERROR] psql is required to restore .sql.gz snapshots."
      exit 1
    fi
    gunzip -c "$SNAPSHOT" | psql "$PG_URL"
  else
    if ! command -v pg_restore >/dev/null 2>&1; then
      echo "[ERROR] pg_restore is required to restore PostgreSQL custom dump snapshots."
      exit 1
    fi
    pg_restore --clean --if-exists --no-owner --no-privileges -d "$PG_URL" "$SNAPSHOT"
  fi
  echo "[QuantLoom] PostgreSQL snapshot restored cleanly from $SNAPSHOT"
else
  TARGET_DB="${SQLITE_DB_PATH:-./backend/quantloom_paper.db}"
  mkdir -p "$(dirname "$TARGET_DB")"
  if [[ "$SNAPSHOT" == *.gz ]]; then
    gunzip -c "$SNAPSHOT" > "${TARGET_DB}.restoring"
  else
    cp "$SNAPSHOT" "${TARGET_DB}.restoring"
  fi
  mv -f "${TARGET_DB}.restoring" "$TARGET_DB"
  echo "[QuantLoom] SQLite snapshot restored cleanly to ${TARGET_DB}"
fi
