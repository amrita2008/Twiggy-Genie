#!/usr/bin/env bash
# Back up the Twiggy Genie PostgreSQL database with pg_dump.
# Usage: deploy/backup.sh
# Environment (optional):
#   BACKUP_DIR        destination directory (default: /var/backups/twiggy)
#   RETENTION_DAYS    days to keep (default: 7)
#   COMPOSE_FILE       compose file (default: deploy/docker-compose.yml)
#   ENV_FILE          env file (default: .env)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/twiggy}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
COMPOSE_FILE="${COMPOSE_FILE:-deploy/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"

cd "${PROJECT_ROOT}"
mkdir -p "${BACKUP_DIR}"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TMP_FILE="${BACKUP_DIR}/.twiggy_${TIMESTAMP}.sql.gz.tmp"
FINAL_FILE="${BACKUP_DIR}/twiggy_${TIMESTAMP}.sql.gz"

cleanup() {
    rm -f "${TMP_FILE}"
}
trap cleanup EXIT

# Dump via the Compose db service. Credentials stay inside the container;
# pg_dump connects over the local socket and no password is printed.
if ! docker compose --env-file "${ENV_FILE}" --project-directory . -f "${COMPOSE_FILE}" exec -T db \
        pg_dump --clean --if-exists -U twiggy -d twiggy | gzip > "${TMP_FILE}"; then
    echo "backup failed: pg_dump did not complete" >&2
    exit 1
fi

if [ ! -s "${TMP_FILE}" ]; then
    echo "backup failed: empty dump" >&2
    exit 1
fi

mv "${TMP_FILE}" "${FINAL_FILE}"
trap - EXIT

# Rotate old backups.
find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'twiggy_*.sql.gz' -mtime +"${RETENTION_DAYS}" -delete

echo "backup created: ${FINAL_FILE}"
ls -lh "${FINAL_FILE}"
