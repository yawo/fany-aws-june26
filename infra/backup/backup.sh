#!/usr/bin/env bash
# Fany PostgreSQL backup script.
# Runs pg_dump, compresses the output, and prunes backups older than 7 days.
#
# Required env vars (with defaults):
#   POSTGRES_USER  (default: fany)
#   POSTGRES_DB    (default: fany)
#   POSTGRES_HOST  (default: postgres)
#   POSTGRES_PORT  (default: 5432)
#   BACKUP_DIR     (default: /backups)
#   RETENTION_DAYS (default: 7)

set -euo pipefail

POSTGRES_USER="${POSTGRES_USER:-fany}"
POSTGRES_DB="${POSTGRES_DB:-fany}"
POSTGRES_HOST="${POSTGRES_HOST:-postgres}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="${BACKUP_DIR}/${POSTGRES_DB}_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}"

echo "[$(date -Iseconds)] Starting backup of ${POSTGRES_DB}@${POSTGRES_HOST}..."

pg_dump \
  -h "${POSTGRES_HOST}" \
  -p "${POSTGRES_PORT}" \
  -U "${POSTGRES_USER}" \
  -d "${POSTGRES_DB}" \
  --no-owner \
  --no-acl \
  --format=plain \
  | gzip > "${BACKUP_FILE}"

FILESIZE=$(stat -c%s "${BACKUP_FILE}" 2>/dev/null || stat -f%z "${BACKUP_FILE}")
echo "[$(date -Iseconds)] Backup complete: ${BACKUP_FILE} (${FILESIZE} bytes)"

# Prune old backups
echo "[$(date -Iseconds)] Pruning backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "*.sql.gz" -type f -mtime "+${RETENTION_DAYS}" -delete

REMAINING=$(find "${BACKUP_DIR}" -name "*.sql.gz" -type f | wc -l)
echo "[$(date -Iseconds)] Done. ${REMAINING} backup(s) retained."
