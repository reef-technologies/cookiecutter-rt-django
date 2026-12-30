#!/usr/bin/env bash
# The host collector of the vulnerability scanning (RT-135) as an application of its own: installs a
# daily timer, whose run picks the current release, checks its signature and runs it once. See README.md.
#
#   rt-security-collector.sh install [--login-file FILE] [--owner LOGIN] [--min-age-hours N]
#   rt-security-collector.sh run       one run now
#   rt-security-collector.sh remove    takes everything away again
#
# install can run again at any time, such as in each deploy of a project. It changes nothing on a host
# whose collector works, also when another project installed it.
#
# This script is also in the image. A release that has worked replaces the script on the host with its
# own, so the way a release is run, such as its mounts, can change with the release.
set -euo pipefail
export LC_ALL=C

# Raise it with each change of this file: install does not replace a newer script with an older one.
LAUNCHER=3

IMAGE="${RT_SECURITY_IMAGE:-ghcr.io/reef-technologies/rt-security-collector}"
CHANNEL=1
GATEWAY="${RT_SECURITY_GATEWAY_URL:-https://loki.reef.pl/rt-security/upload-url}"
# The only signer whose images run here: the publishing workflow, on the protected branch.
SIGNER="${RT_SECURITY_SIGNER:-https://github.com/reef-technologies/rt-security/.github/workflows/collector.yml@refs/heads/master}"
ISSUER="${RT_SECURITY_ISSUER:-https://token.actions.githubusercontent.com}"
COSIGN="${RT_SECURITY_COSIGN:-ghcr.io/sigstore/cosign/cosign:v3.1.7@sha256:14c59b6bf8c81a92558aef3628978860e0ca4997797cff8d1bb363d61266134d}"
PAUSE="${RT_SECURITY_PAUSE:-30}"
LIMIT="${RT_SECURITY_LIMIT:-3h}"  # for the first run of a release; RuntimeMaxSec leaves time for the one before

NAME=rt-security-collector
ROOT="${RT_SECURITY_ROOT:-}"  # for the tests
BIN="$ROOT/usr/local/sbin/$NAME"
CONFIG="$ROOT/etc/$NAME/config"
STATE="$ROOT/var/lib/$NAME"
UNITS="$ROOT/etc/systemd/system"
IN_IMAGE="/usr/local/share/$NAME.sh"

say() { echo "$NAME: $*"; }
fail() { local code="$1"; shift; echo "$NAME: $*" >&2; exit "$code"; }

# --- configuration ------------------------------------------------------------------

# setting <file> <key>: the value of a KEY=value line, read as Docker Compose reads an .env. The file is
# not sourced: it belongs to a project, and this script runs as root.
setting() {
  local value
  value=$(sed -nE "s/^[[:space:]]*(export[[:space:]]+)?$2=//p" "$1" 2> /dev/null | tail -n 1 | tr -d '\r') || true
  if [[ "$value" =~ ^\"([^\"]*)\" || "$value" =~ ^\'([^\']*)\' ]]; then
    value="${BASH_REMATCH[1]}"
  else
    value="${value%%[[:space:]]#*}"
    value="${value%"${value##*[![:space:]]}"}"
  fi
  printf '%s' "$value"
}

# put <key> <value>: writes one line of the configuration.
put() {
  local kept
  kept=$(grep -v "^$1=" "$CONFIG" 2> /dev/null) || true
  (umask 077 && printf '%s%s=%s\n' "${kept:+$kept$'\n'}" "$1" "$2" > "$CONFIG.new")
  mv "$CONFIG.new" "$CONFIG"
}

# server <url>: the name of the server in it.
server() {
  local name="${1#*://}"
  name="${name%%/*}"
  name="${name##*@}"
  name="${name%%:*}"
  printf '%s' "${name,,}"
}

# login <file>: the host's login on the monitoring gateway, from this file. When its LOKI_URL names another
# server, the login is for that one, and this gateway must not get it. Older projects have no LOKI_URL.
login() {
  local loki
  loki=$(setting "$1" LOKI_URL)
  [ -z "$loki" ] || [ "$(server "$loki")" = "$(server "$GATEWAY")" ] || return 1
  GATEWAY_USER=$(setting "$1" LOKI_USER)
  GATEWAY_PASSWORD=$(setting "$1" LOKI_PASSWORD)
  [ -n "$GATEWAY_USER" ] && [ -n "$GATEWAY_PASSWORD" ]
}

# The file with the login: the one that the configuration names, or the configuration itself.
login_file() {
  local file
  file=$(setting "$CONFIG" LOGIN_FILE)
  printf '%s' "${file:-$CONFIG}"
}

check_host() {
  [ -n "$ROOT" ] || [ "$(id -u)" = 0 ] || fail 2 "run it as root"
  [ "$(uname -m)" = x86_64 ] || fail 2 "there is no image for $(uname -m) yet"
  [ -s "$ROOT/var/lib/dpkg/status" ] || fail 2 "only Debian and Ubuntu hosts are supported"
  command -v systemctl > /dev/null || fail 2 "the host has no systemd"
  docker version > /dev/null 2>&1 || fail 1 "Docker does not answer"
}

# --- install and remove ---------------------------------------------------------------

# write_unit <name>: writes a unit from standard input, and notes when it changed.
write_unit() {
  local new
  new=$(cat)
  if [ "$new" != "$(cat "$UNITS/$1" 2> /dev/null || true)" ]; then
    printf '%s\n' "$new" > "$UNITS/$1"
    UNITS_CHANGED=1
  fi
}

# Type=simple, as older versions of systemd do not start a oneshot unit again after a failure.
# The exit codes 2 and 3 are for what an hour does not change: the wrong host, or no login.
units() {
  UNITS_CHANGED=""
  write_unit "$NAME.service" << UNIT
[Unit]
Description=Host collector of the vulnerability scanning
Documentation=https://github.com/reef-technologies/rt-security/tree/master/collector
Wants=network-online.target
After=network-online.target docker.service
StartLimitIntervalSec=0

[Service]
Type=simple
ExecStart=/usr/local/sbin/$NAME run
RuntimeMaxSec=7h
Restart=on-failure
RestartSec=1h
RestartPreventExitStatus=2 3
UNIT
  # Before the central scan at 05:40 UTC, and not all hosts at once.
  write_unit "$NAME.timer" << UNIT
[Unit]
Description=Daily run of the host collector of the vulnerability scanning

[Timer]
OnCalendar=*-*-* 00:00:00 UTC
RandomizedDelaySec=3h
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  [ -z "$UNITS_CHANGED" ] || systemctl daemon-reload
}

install_collector() {
  local file="" owner="" hours="" installed source
  local other=""  # set when another project of the host has installed the collector: its options stay
  while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || fail 2 "$1 needs a value"
    case "$1" in
      --login-file) file="$2" ;;
      --owner) owner="$2" ;;
      --min-age-hours) hours="$2" ;;
      *) fail 2 "unknown option $1" ;;
    esac
    shift 2
  done
  [[ "$hours" =~ ^[0-9]*$ ]] || fail 2 "--min-age-hours needs a number"
  check_host
  source=$(readlink -f "${BASH_SOURCE[0]:-}") || true
  [ -f "$source" ] || fail 2 "save this script to a file first"

  if [ -n "$file" ]; then
    file=$(readlink -e "$file") || fail 2 "the file with the login does not exist"
    login "$file" || fail 3 "not installed: $file has no LOKI_USER and LOKI_PASSWORD for $(server "$GATEWAY")"
  elif ! login "$(login_file)"; then
    fail 3 "not installed: give --login-file, or write LOKI_USER and LOKI_PASSWORD to $CONFIG"
  fi

  install -d -m 0700 "$(dirname "$CONFIG")" "$STATE"
  if [ -n "$file" ] && [ "$file" != "$(login_file)" ]; then
    if login "$(login_file)"; then
      say "already installed, with the login of $(login_file)"
      other=1
    else
      put LOGIN_FILE "$file"
    fi
  fi
  [ -z "$owner" ] || [ -n "$other" ] || put OWNER "$owner"
  [ -z "$hours" ] || [ -n "$other" ] || put MIN_AGE_HOURS "$hours"

  installed=$(sed -n 's/^LAUNCHER=//p' "$BIN" 2> /dev/null) || true
  if [ "${installed:-0}" -lt "$LAUNCHER" ]; then
    install -d "$(dirname "$BIN")"
    install -m 0755 "$source" "$BIN.new"
    mv "$BIN.new" "$BIN"
  fi
  # The script on the host may be newer than this one, and so may be its units.
  "$BIN" units
  systemctl enable --now "$NAME.timer"
  if [ ! -s "$STATE/good" ]; then
    # Without waiting: after a failed run, systemd may hold a start back until the next try, an hour later.
    systemctl start --no-block "$NAME.service"
    login "$(login_file)"
    say "installed; the first run has started and reports as $GATEWAY_USER. See: journalctl -u $NAME"
  fi
}

remove_collector() {
  systemctl disable --now "$NAME.timer" 2> /dev/null || true
  systemctl stop "$NAME.service" 2> /dev/null || true
  docker rm -f "$NAME" > /dev/null 2>&1 || true
  docker volume rm "$NAME" > /dev/null 2>&1 || true
  docker images -q "$IMAGE" 2> /dev/null | sort -u | xargs -r docker image rm -f > /dev/null 2>&1 || true
  # Every file by its full name: no variable that is empty by mistake can make this remove anything else.
  cd "${ROOT:-/}"
  rm -f etc/systemd/system/rt-security-collector.service etc/systemd/system/rt-security-collector.timer
  rm -f usr/local/sbin/rt-security-collector etc/rt-security-collector/config
  rm -f var/lib/rt-security-collector/good var/lib/rt-security-collector/lock
  rm -f var/lib/rt-security-collector/launcher.new var/lib/rt-security-collector/waiting
  rmdir var/lib/rt-security-collector etc/rt-security-collector 2> /dev/null || true
  systemctl daemon-reload
  say "removed"
}

# --- the daily run ----------------------------------------------------------------------

# Whether our workflow signed this image. Tried twice, as the answer needs the registry and Sigstore.
signed() {
  local answer attempt
  for attempt in 1 2; do
    if answer=$(docker run --rm "$COSIGN" verify --certificate-identity "$SIGNER" \
      --certificate-oidc-issuer "$ISSUER" "$1" 2>&1 > /dev/null); then
      return 0
    fi
    [ "$attempt" = 2 ] || sleep "$PAUSE"
  done
  tail -n 5 <<< "$answer" >&2
  return 1
}

# age <image>: the hours since it was built; 0 when that is not known.
age() {
  local created
  created=$(docker image inspect --format '{{.Created}}' "$1" 2> /dev/null) || true
  created=$(date -d "${created:-now}" +%s 2> /dev/null) || created=$(date +%s)
  echo $((($(date +%s) - created) / 3600))
}

# Sets CANDIDATE to the digest of a release to change to, or to nothing, and UPDATE to what happened.
# The host's record carries UPDATE, so a host that does not follow the releases is seen from outside.
look_for_release() {
  local answer digest hours waiting waited
  CANDIDATE=""
  if ! answer=$(docker pull "$IMAGE:$CHANNEL" 2>&1); then
    tail -n 5 <<< "$answer" >&2
    UPDATE="unreachable: the registry gave no release"
    return
  fi
  digest=$(sed -nE 's/^Digest: (sha256:[0-9a-f]{64})$/\1/p' <<< "$answer" | tail -n 1)
  if [ -z "$digest" ]; then
    UPDATE="unreachable: Docker named no digest"
  elif [ "$digest" = "$GOOD" ]; then
    UPDATE="current"
    rm -f "$STATE/waiting"
  elif ! signed "$IMAGE@$digest"; then
    UPDATE="refused: no valid signature on $digest"
    docker image rm -f "$IMAGE:$CHANNEL" "$IMAGE@$digest" > /dev/null 2>&1 || true
  else
    hours=$(age "$IMAGE@$digest")
    # The first run takes any release: there is nothing else to run.
    if [ -z "$GOOD" ] || [ "$hours" -ge "$MIN_AGE_HOURS" ]; then
      UPDATE="updated to $digest"
      CANDIDATE="$digest"
      rm -f "$STATE/waiting"
      return
    fi
    UPDATE="waiting: $digest is $hours of $MIN_AGE_HOURS hours old"
    # A newer release does not start the wait again, or releases that follow each other faster than it would
    # keep the host on an old one for good. The host takes the one it has waited for, and then waits for the next.
    waiting=$(cat "$STATE/waiting" 2> /dev/null) || true
    [ "$waiting" != "$digest" ] || return 0
    if [ -n "$waiting" ] && docker pull "$IMAGE@$waiting" > /dev/null 2>&1; then
      waited=$(age "$IMAGE@$waiting")
      if [ "$waited" -ge "$MIN_AGE_HOURS" ]; then
        if signed "$IMAGE@$waiting"; then
          UPDATE="updated to $waiting"
          CANDIDATE="$waiting"
        fi
      elif [ "$waited" -ge "$hours" ]; then
        UPDATE="waiting: $waiting is $waited of $MIN_AGE_HOURS hours old"
        docker image rm "$IMAGE:$CHANNEL" "$IMAGE@$digest" > /dev/null 2>&1 || true
        return
      fi  # else the tag went back to an earlier release, and the host goes with it
    fi
    echo "$digest" > "$STATE/waiting"
  fi
}

# Runs a release the way its own script does it. One that hangs has failed too.
try_release() {
  docker run --rm --network none --entrypoint cat "$IMAGE@$1" "$IN_IMAGE" > "$STATE/launcher.new" \
    && bash -n "$STATE/launcher.new" \
    && timeout -k 60 "$LIMIT" bash "$STATE/launcher.new" collect "$1" "$UPDATE"
}

run() {
  check_host
  install -d -m 0700 "$STATE"
  exec 9> "$STATE/lock"
  if ! flock -n 9; then
    say "another run is in progress. See: journalctl -u $NAME"
    return
  fi
  login "$(login_file)" || fail 3 "$(login_file) has no LOKI_USER and LOKI_PASSWORD for $(server "$GATEWAY")"
  GOOD=$(cat "$STATE/good" 2> /dev/null) || true
  MIN_AGE_HOURS=$(setting "$CONFIG" MIN_AGE_HOURS)
  MIN_AGE_HOURS="${MIN_AGE_HOURS:-24}"

  look_for_release
  say "$UPDATE"
  if [ -n "$CANDIDATE" ]; then
    if try_release "$CANDIDATE"; then
      echo "$CANDIDATE" > "$STATE/good.new"
      mv "$STATE/good.new" "$STATE/good"
      # Not written over the old file: this shell is still reading it.
      install -m 0755 "$STATE/launcher.new" "$BIN.new"
      mv "$BIN.new" "$BIN"
      "$BIN" units
      [ -z "$GOOD" ] || docker image rm "$IMAGE@$GOOD" > /dev/null 2>&1 || true
      return
    fi
    UPDATE="failed: $CANDIDATE did not work"
    say "$UPDATE" >&2
  fi
  [ -n "$GOOD" ] || fail 1 "there is no earlier release to run"
  # Whatever the exit code of the container means, it is worth another try in an hour.
  bash "$BIN" collect "$GOOD" "$UPDATE" || fail 1 "the run failed"
}

# collect <digest> <what happened to the update>: one run of a release that was checked before.
collect() {
  local mounts=() path
  login "$(login_file)" || fail 3 "$(login_file) has no LOKI_USER and LOKI_PASSWORD for $(server "$GATEWAY")"
  # What Syft catalogs: the package database and the OS release.
  for path in /var/lib/dpkg /etc/os-release /usr/lib/os-release; do
    [ ! -e "$ROOT$path" ] || mounts+=(-v "$path:/hostpkg$path:ro")
  done
  # What the host record reads: pending updates, automatic updates, reboot, AWS CLI.
  for path in /etc/apt /var/lib/apt /etc/systemd/system /var/log /run /usr/local; do
    [ ! -e "$ROOT$path" ] || mounts+=(-v "$path:/host$path:ro")
  done
  # Left behind when an earlier run was killed.
  docker rm -f "$NAME" > /dev/null 2>&1 || true
  # The values of the variables are not on the command line, where every user of the host could read them.
  GATEWAY_URL="$GATEWAY" GATEWAY_USER="$GATEWAY_USER" GATEWAY_PASSWORD="$GATEWAY_PASSWORD" \
    OWNER="$(setting "$CONFIG" OWNER)" UPDATE="$2" RUN_ONCE=1 DRY_RUN="${RT_SECURITY_DRY_RUN:-0}" \
    docker run --rm --init --name "$NAME" --memory 1536m --cpus 1 \
    -e GATEWAY_URL -e GATEWAY_USER -e GATEWAY_PASSWORD -e OWNER -e UPDATE -e RUN_ONCE -e DRY_RUN \
    -v /var/run/docker.sock:/var/run/docker.sock "${mounts[@]}" -v "$NAME:/var/lib/$NAME" \
    "$IMAGE@$1"
}

case "${1:-}" in
  install) shift; install_collector "$@" ;;
  run) run ;;
  remove) check_host; remove_collector ;;
  units) units ;;                      # called by install, and after an update
  collect) collect "$2" "${3:-}" ;;    # called by run, in the script of the release
  signed) signed "$2" ;;               # called by the publishing workflow
  *) sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; exit 2 ;;
esac
