#!/usr/bin/env bash
# Restore a backup made by backup.sh. DESTRUCTIVE: replaces the target database and storage contents.
# Usage: DATABASE_URL=... STORAGE_DIR=... scripts/restore.sh backups/<timestamp>
set -euo pipefail
SRC="${1:?backup directory}"
: "${DATABASE_URL:?set DATABASE_URL}"
STORAGE_DIR="${STORAGE_DIR:-./storage}"
( cd "$SRC" && sha256sum --check SHA256SUMS )
pg_restore --clean --if-exists --no-owner --dbname="${DATABASE_URL/postgresql+psycopg/postgresql}" "$SRC/db.dump"
mkdir -p "$STORAGE_DIR" && tar -xzf "$SRC/storage.tar.gz" -C "$STORAGE_DIR"
echo "Restored from $SRC"
