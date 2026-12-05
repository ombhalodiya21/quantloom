#!/usr/bin/env bash
# Safe automated SQLite/PostgreSQL snapshot script with 7-day rolling retention
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"

echo "[SECURITY WARNING] Database backups contain Fernet-encrypted BYOK credentials ONLY."
echo "[SECURITY WARNING] Back up MASTER_ENCRYPTION_KEY separately in an offline password manager/KMS — backups CANNOT be decrypted without it!"

if [[ -n "${DATABASE_URL:-}" && "${DATABASE_URL}" == postgresql* ]]; then
  if ! command -v pg_dump >/dev/null 2>&1; then
    echo "[ERROR] pg_dump is not installed on PATH; cannot back up PostgreSQL DATABASE_URL."
    exit 1
  fi
  # Strip SQLAlchemy driver suffix (+asyncpg, +psycopg2, etc.) so libpq pg_dump accepts the URI
  PG_URL="${DATABASE_URL/postgresql+asyncpg:\/\//postgresql://}"
  PG_URL="${PG_URL/postgresql+psycopg2:\/\//postgresql://}"
  PG_URL="${PG_URL/postgresql+psycopg:\/\//postgresql://}"
  PG_URL="${PG_URL/postgres:\/\//postgresql://}"
  OUT_FILE="${BACKUP_DIR}/quantloom_pg_${STAMP}.pg.dump"
  pg_dump --format=custom --no-owner --no-acl "${PG_URL}" -f "${OUT_FILE}"
  echo "[QuantLoom] PostgreSQL custom dump written to ${OUT_FILE}"
else
  DB_PATH="${SQLITE_DB_PATH:-./backend/quantloom_paper.db}"
  if [[ ! -f "${DB_PATH}" ]]; then
    echo "[QuantLoom] SQLite database not found at ${DB_PATH}; skipping snapshot."
    exit 0
  fi
  RAW_COPY="${BACKUP_DIR}/quantloom_sqlite_${STAMP}.db"
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "${DB_PATH}" ".backup '${RAW_COPY}'"
  else
    python3 -c "import sqlite3, sys; src=sqlite3.connect(sys.argv[1]); dst=sqlite3.connect(sys.argv[2]); src.backup(dst); dst.close(); src.close()" "${DB_PATH}" "${RAW_COPY}"
  fi
  gzip -f "${RAW_COPY}"
  echo "[QuantLoom] SQLite hot backup written to ${RAW_COPY}.gz"
fi

# Enforce 7-day rolling retention across both PostgreSQL dumps and gzipped SQLite snapshots
find "${BACKUP_DIR}" -type f \( -name "quantloom_*.gz" -o -name "quantloom_*.dump" \) -mtime +"${RETENTION_DAYS}" -delete
echo "[QuantLoom] Retention cleanup complete (>${RETENTION_DAYS} days pruned)."
