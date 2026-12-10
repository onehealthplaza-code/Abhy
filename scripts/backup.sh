#!/usr/bin/env bash
# Back up the database and private product storage into ./backups/<timestamp>/.
# Usage: DATABASE_URL=postgresql://user:pass@host:5432/nexora STORAGE_DIR=./storage scripts/backup.sh
set -euo pipefail
: "${DATABASE_URL:?set DATABASE_URL}"
STORAGE_DIR="${STORAGE_DIR:-./storage}"
OUT="${BACKUP_DIR:-./backups}/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"
pg_dump --format=custom --no-owner --dbname="${DATABASE_URL/postgresql+psycopg/postgresql}" --file="$OUT/db.dump"
tar -czf "$OUT/storage.tar.gz" -C "$STORAGE_DIR" .
( cd "$OUT" && sha256sum db.dump storage.tar.gz > SHA256SUMS )
echo "Backup written to $OUT"
