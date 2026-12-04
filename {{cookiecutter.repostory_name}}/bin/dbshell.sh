#!/bin/bash
set -euo pipefail

if [ "$(basename "$0")" == 'bin' ]; then
  cd ..
fi

DATABASE_URL="$(docker compose config --environment | sed -n 's/^DATABASE_URL=//p')"
if [ -z "$DATABASE_URL" ]; then
  echo "DATABASE_URL is not set in .env" >&2
  exit 1
fi

if [[ "$DATABASE_URL" =~ "@db:" ]]; then
  DOCKER_NETWORK={{cookiecutter.repostory_name}}_default
else
  DOCKER_NETWORK=host
fi

# this works even if `app` container doesn't have psql installed (where `bin/run-manage-py.sh dbshell` fails)
docker run -it --rm --network "$DOCKER_NETWORK" "${DBSHELL_IMAGE:-postgres:14-alpine}" psql "$DATABASE_URL"
