#!/bin/bash
set -euo pipefail

if [ -n "${BACKUP_LOCAL_ROTATE_KEEP_LAST:-}" ]; then
    echo "Rotating backup files - keeping ${BACKUP_LOCAL_ROTATE_KEEP_LAST} last ones"
    # file names hold the dump date (db_dump_YYYY-MM-DD_HHMMSS), so this lists the newest first;
    # delete all after the kept ones
    files_to_delete=$(find "$BACKUP_LOCAL_DIR" -name "*.dump.zstd" | sort -r | tail -n "+$((BACKUP_LOCAL_ROTATE_KEEP_LAST + 1))")
    echo "$files_to_delete" | xargs --no-run-if-empty rm
    echo "Removed:"
    echo "$files_to_delete"
else
    echo "BACKUP_LOCAL_ROTATE_KEEP_LAST is not set, skipping backup rotation"
fi
