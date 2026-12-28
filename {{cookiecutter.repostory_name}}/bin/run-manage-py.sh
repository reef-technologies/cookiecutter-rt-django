#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec app python manage.py "$@"
