#!/bin/bash
# Run in a disposable postgres:17 container via nox -s test_restore_db.
set -euo pipefail

restore="$PWD/{{cookiecutter.repostory_name}}/backups/bin/restore-db.sh"
cd "$(mktemp -d)"
initdb -D data -A trust --no-sync >/dev/null
pg_ctl -D data -o "-c listen_addresses=" -l postgres.log -w start
trap 'pg_ctl -D data -m fast -w stop' EXIT
export DATABASE_URL=postgres SENTRY_DSN='' PATH="$PWD:$PATH"

sql() {
    psql -XAtq -v ON_ERROR_STOP=1 -c "$1" "$DATABASE_URL"
}

# A download can fail after delivering the entire archive, e.g. on checksum verification.
cat > uv <<'B2'
#!/bin/bash
set -eu
[[ "$1 $2 $3" == "run b2 cat" ]]
cat backup.dump
exit "$B2_STATUS"
B2
chmod +x uv

sql "CREATE TABLE items (id int PRIMARY KEY);
     INSERT INTO items SELECT generate_series(1, 20000);
     CREATE TABLE notes (body text);
     INSERT INTO notes VALUES ('COMMIT;');
     SELECT lo_from_bytea(12345, 'backup'::bytea);"
pg_dump -Fc --compress=zstd "$DATABASE_URL" > backup.dump
head -c "$(( $(stat -c %s backup.dump) * 3 / 4 ))" backup.dump > truncated.dump
sql "TRUNCATE items, notes;
     INSERT INTO items VALUES (42);
     INSERT INTO notes VALUES ('original');
     SELECT lo_put(12345, 0, 'before'::bytea);"

state() {
    sql "SELECT count(*), min(id), max(id), (SELECT body FROM notes), encode(lo_get(12345), 'escape') FROM items"
}

expect_rollback() {
    local status=0 actual
    "$restore" "$1" >/dev/null || status=$?
    actual=$(state)
    if [[ $status != "$2" || $actual != '1|42|42|original|before' ]]; then
        echo "Expected exit $2 and unchanged data for $1, got exit $status and $actual" >&2
        exit 1
    fi
}

expect_rollback truncated.dump 1
B2_STATUS=23 expect_rollback b2://bucket/backup.dump 23

# Force a failure when pg_restore adds the primary key, after restoring large objects.
sql 'ALTER TABLE items DROP CONSTRAINT items_pkey; CREATE TABLE items_pkey (n int);'
expect_rollback backup.dump 3
sql 'DROP TABLE items_pkey'

for source in backup.dump b2id://123; do
    sql 'TRUNCATE items, notes'
    B2_STATUS=0 "$restore" "$source" >/dev/null
    [[ $(state) == '20000|1|20000|COMMIT;|backup' ]]
done
