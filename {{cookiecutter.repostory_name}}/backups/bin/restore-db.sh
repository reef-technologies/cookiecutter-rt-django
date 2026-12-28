#!/bin/bash
set -euo pipefail
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
source "${SCRIPT_DIR}/common.sh"

if [[ $# -ne 1 ]]; then
    echo "Usage: ./restore-db.sh <FILE>"
    "${SCRIPT_DIR}"/list-backups.sh
    exit 2
fi

# pg_dump ignores --if-exists for custom-format dumps. Pass it to pg_restore so --clean
# can restore into a database that lacks some objects.
# pg_restore 17 starts the script with "SET transaction_timeout = 0", which servers before
# PostgreSQL 17 reject, so that line is dropped from the script's header for them.
if (( $(psql -XAtc "SHOW server_version_num" "$DATABASE_URL") < 170000 )); then
    DROP_UNKNOWN_SETTINGS=(sed '1,50{/^SET transaction_timeout = 0;$/d}')
else
    DROP_UNKNOWN_SETTINGS=(cat)
fi

if [[ "$1" == b2://* || "$1" == b2id://* ]]; then
    READ_DUMP=(uv run b2 cat "$1")
else
    READ_DUMP=(cat -- "$1")
fi

# psql --single-transaction commits at EOF even when the download or pg_restore failed.
# Send COMMIT only after the whole pipeline succeeds. On failure, closing the connection
# rolls back the open transaction. ON_ERROR_STOP also stops on the first SQL error.
{
    echo 'BEGIN;'
    "${READ_DUMP[@]}" | pg_restore --clean --if-exists -f - | "${DROP_UNKNOWN_SETTINGS[@]}" &&
        echo 'COMMIT;'
} | psql -X --quiet -v ON_ERROR_STOP=1 "$DATABASE_URL"

echo 'restore finished'
