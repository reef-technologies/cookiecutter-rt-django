#!/bin/bash
set -euxo pipefail
RELPATH="$(dirname "$0")"
ABSPATH="$(realpath "$RELPATH")"

cd "$ABSPATH"

# Read only the hostname: .env uses Docker Compose syntax, so sourcing it would run values as
# bash code, and with tracing on it would print every secret in it.
NGINX_HOST="$(sed -n 's/^NGINX_HOST=//p' ./.env | tail -n 1 | tr -d '\r"'"'"'')"
: "${NGINX_HOST:?NGINX_HOST is empty in .env - set it to the hostname this deployment serves}"
mkdir -p "$ABSPATH/letsencrypt/etc/dhparams"

docker run -it --rm \
      -v "$ABSPATH/letsencrypt/etc:/etc/letsencrypt" \
      alpine/openssl \
      dhparam -out /etc/letsencrypt/dhparams/dhparam.pem 2048

docker run --entrypoint certbot -it --rm \
      -v "$ABSPATH/letsencrypt/etc:/etc/letsencrypt" \
      -p 80:80\
      ghcr.io/reef-technologies/nginx-rt:v1.4.1 \
      certonly \
      --standalone --preferred-challenges http\
      -d "$NGINX_HOST"
