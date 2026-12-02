#!/bin/bash
set -euo pipefail
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
source "${SCRIPT_DIR}/common.sh"

check_env_vars DATABASE_URL

TARGET_FILENAME="db_dump_$(date +%Y-%m-%d_%H%M%S).Fc.dump.zstd"

DUMP_DB_TO_STDOUT=(
  pg_dump -Fc --compress=zstd -c --if-exists "$DATABASE_URL"
)

if [ -n "${B2_BUCKET}" ]; then
  "${DUMP_DB_TO_STDOUT[@]}" | "${SCRIPT_DIR}"/backup-file-to-b2.sh - "${TARGET_FILENAME}"
else
  mkdir -p "$BACKUP_LOCAL_DIR"
  TARGET="$BACKUP_LOCAL_DIR/$TARGET_FILENAME"
  # Dump under a name that listing, rotation and metrics ignore, and publish it only once pg_dump
  # succeeds. A failed run leaves its .partial file behind; the next run removes it.
  find "$BACKUP_LOCAL_DIR" -maxdepth 1 -name "*.dump.zstd.partial" -delete
  "${DUMP_DB_TO_STDOUT[@]}" > "$TARGET.partial"
  mv "$TARGET.partial" "$TARGET"

  if [ -n "${EMAIL_HOST:-}" ] && [ -n "${EMAIL_TARGET:-}" ]; then
    "${SCRIPT_DIR}"/backup-db-to-email.sh "${TARGET}"
  fi
fi

echo "$TARGET_FILENAME"