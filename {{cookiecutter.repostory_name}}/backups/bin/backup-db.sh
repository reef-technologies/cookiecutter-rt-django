#!/bin/bash
set -euo pipefail
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
source "${SCRIPT_DIR}/common.sh"

check_env_vars DATABASE_URL

# nanoseconds keep names unique when a scheduled and a pre-deploy backup start in the same second
TARGET_FILENAME="db_dump_$(date +%Y-%m-%d_%H%M%S_%N).Fc.dump.zstd"

DUMP_DB_TO_STDOUT=(
  pg_dump -Fc --compress=zstd -c --if-exists "$DATABASE_URL"
)

if [ -n "${B2_BUCKET}" ]; then
  "${DUMP_DB_TO_STDOUT[@]}" | "${SCRIPT_DIR}"/backup-file-to-b2.sh - "${TARGET_FILENAME}"
else
  mkdir -p "$BACKUP_LOCAL_DIR"
  TARGET="$BACKUP_LOCAL_DIR/$TARGET_FILENAME"
  # Dump into this run's own file, under a name that listing, rotation and metrics ignore, and publish
  # it only once pg_dump succeeds. Scheduled and pre-deploy backups can overlap, so a run removes only
  # its own file; ones left by killed runs are removed after a day without writes.
  find "$BACKUP_LOCAL_DIR" -maxdepth 1 -name "*.partial" -mmin +1440 -delete
  PARTIAL="$(mktemp --suffix=.partial "$TARGET.XXXXXX")"
  "${DUMP_DB_TO_STDOUT[@]}" > "$PARTIAL" || { status=$?; rm -f "$PARTIAL"; exit "$status"; }
  mv "$PARTIAL" "$TARGET"

  if [ -n "${EMAIL_HOST:-}" ] && [ -n "${EMAIL_TARGET:-}" ]; then
    "${SCRIPT_DIR}"/backup-db-to-email.sh "${TARGET}"
  fi
fi

echo "$TARGET_FILENAME"