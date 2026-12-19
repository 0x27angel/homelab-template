#!/usr/bin/env bash
# Radicale self-check. Unauthenticated checks need no secrets; the authenticated
# check runs when RADICALE_USER and RADICALE_PASSWORD are set, e.g.
#   RADICALE_USER=assistant RADICALE_PASSWORD=... ./verify.sh
#
# Expected codes are the observed truth for this config:
#   /                      -> 302 (redirect to the built-in web UI)
#   bad password           -> 401
#   /.well-known/caldav    -> 301 (client discovery still works)
#   PROPFIND own home      -> 207 (Multi-Status)
set -uo pipefail

BASE=${BASE:-http://127.0.0.1:5232}
fail=0

code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

expect() {
  local label=$1 want=$2 got
  shift 2
  got=$(code "$@")
  if [ "$got" = "$want" ]; then
    printf 'ok   %-34s %s\n' "$label" "$got"
  else
    printf 'FAIL %-34s %s (want %s)\n' "$label" "$got" "$want"
    fail=1
  fi
}

expect "anonymous GET /"              302 "$BASE/"
expect "bad password rejected"        401 -u nobody:wrong-password "$BASE/"
expect "anonymous well-known/caldav"  301 "$BASE/.well-known/caldav"

if [ -n "${RADICALE_USER:-}" ] && [ -n "${RADICALE_PASSWORD:-}" ]; then
  expect "$RADICALE_USER own home"    207 -X PROPFIND -H 'Depth: 1' \
    -u "$RADICALE_USER:$RADICALE_PASSWORD" "$BASE/$RADICALE_USER/"
  expect "$RADICALE_USER shared cal"  207 -X PROPFIND -H 'Depth: 1' \
    -u "$RADICALE_USER:$RADICALE_PASSWORD" "$BASE/owner/shared/"
else
  echo "skip authenticated checks (set RADICALE_USER and RADICALE_PASSWORD)"
fi

if [ "$fail" = 0 ]; then echo "PASS"; else echo "FAIL"; fi
exit "$fail"
