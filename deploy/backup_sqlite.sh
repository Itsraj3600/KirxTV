#!/bin/sh
set -eu

DB_PATH="${DB_PATH:-/data/kirxtv.db}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"

mkdir -p "$BACKUP_DIR"

if [ ! -f "$DB_PATH" ]; then
  echo "[backup] Database not found at $DB_PATH, skipping."
  exit 0
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="$BACKUP_DIR/kirxtv_${STAMP}.db"

# Online WAL-safe SQLite backup
sqlite3 "$DB_PATH" ".backup '$OUT_FILE'"
gzip -f "$OUT_FILE"

# Prune backups older than KEEP_DAYS
find "$BACKUP_DIR" -name "kirxtv_*.db.gz" -type f -mtime +"$KEEP_DAYS" -delete

echo "[backup] Created ${OUT_FILE}.gz"
