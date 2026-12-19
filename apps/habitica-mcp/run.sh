#!/bin/sh
# stdio entrypoint for the habitica-mcp container (compose runs `sh /app/run.sh`).
#
# Credentials come from a read-only env file mounted at /creds/profile.env by
# compose.yaml. The third-party npm package gets only the two Habitica values
# it needs; unrelated secrets in that file are not exported into the container.
#
# Single source of truth: no copy into the build context, no `-e` on a command
# line (nothing in `ps`), and a container recreate re-reads the same file.
set -eu

CREDS=${HABITICA_CREDS_FILE:-/creds/profile.env}

HABITICA_USER_ID=$(sed -n 's/^HABITICA_USER_ID=//p' "$CREDS" | head -n 1)
HABITICA_API_TOKEN=$(sed -n 's/^HABITICA_API_TOKEN=//p' "$CREDS" | head -n 1)
export HABITICA_USER_ID HABITICA_API_TOKEN

# A single-file bind mount is pinned to the inode the file had when the container was
# created. Rewriting the host .env by rename-replace (editor save, or a writer script)
# orphans that inode: this mount keeps serving the OLD content, the vars come out empty,
# upstream exits 1 and Hermes surfaces only "Connection closed". Say the fix out loud.
if [ -z "$HABITICA_USER_ID" ] || [ -z "$HABITICA_API_TOKEN" ]; then
  echo "habitica-mcp: HABITICA_USER_ID / HABITICA_API_TOKEN not found in $CREDS" >&2
  echo "If .env was just edited or the token rotated, the bind mount is stale — recreate the container:" >&2
  echo "  docker compose -f ./compose.yaml up -d --force-recreate habitica-mcp" >&2
  exit 1
fi

exec node /app/index.js
