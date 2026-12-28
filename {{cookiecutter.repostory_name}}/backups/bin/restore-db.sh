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

# pg_restore --single-transaction suppresses the COMMIT it otherwise emits after large
# objects. Its only COMMIT now precedes a short comment and \unrestrict in pg_restore 17.
# Hold back the last 4 KiB instead of matching "COMMIT;" in SQL or COPY data.
stream_except_footer() {
    local footer_bytes=4096 head_pid
    # Send the body straight to psql (fd 3) and only the tail to the command substitution.
    exec 4> >(head -c "-$footer_bytes" >&3)
    head_pid=$!
    tee /dev/fd/4 | tail -c "$footer_bytes" || return
    # Close the pipe to head and check that it sent the whole body before releasing the tail.
    exec 4>&-
    wait "$head_pid"
}

# On failure psql disconnects with the transaction open, so PostgreSQL rolls it back.
{
    footer=$(
        "${READ_DUMP[@]}" |
            pg_restore --single-transaction --clean --if-exists -f - |
            "${DROP_UNKNOWN_SETTINGS[@]}" |
            stream_except_footer
    ) && printf '%s\n' "$footer"
} 3>&1 | psql -X --quiet -v ON_ERROR_STOP=1 "$DATABASE_URL"

echo 'restore finished'
