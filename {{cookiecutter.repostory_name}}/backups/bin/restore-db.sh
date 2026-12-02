#!/bin/bash
set -euo pipefail
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
source "${SCRIPT_DIR}/common.sh"

if [[ $# -ne 1 ]]; then
    echo "Usage: ./restore-db.sh <FILE>"
    "${SCRIPT_DIR}"/list-backups.sh
    exit 2
fi

# pg_restore writes the restore as SQL and psql runs it in one transaction that stops at the first
# error, so a failed restore leaves the database unchanged. --if-exists: pg_dump ignores it for
# custom-format dumps, so --clean needs it here to restore into a database lacking some objects.
# pg_restore 17 starts the script with "SET transaction_timeout = 0", which servers before
# PostgreSQL 17 reject, so that line is dropped from the script's header for them.
if (( $(psql -XAtc "SHOW server_version_num" "$DATABASE_URL") < 170000 )); then
    DROP_UNKNOWN_SETTINGS=(sed '1,50{/^SET transaction_timeout = 0;$/d}')
else
    DROP_UNKNOWN_SETTINGS=(cat)
fi

restore() {
    pg_restore --clean --if-exists -f - |
        "${DROP_UNKNOWN_SETTINGS[@]}" |
        psql -X --quiet --single-transaction -v ON_ERROR_STOP=1 "$DATABASE_URL"
}

if [[ "$1" == b2://* || "$1" == b2id://* ]]; then
    uv run b2 cat "$1" | restore
else
    restore < "$1"
fi

echo 'restore finished'