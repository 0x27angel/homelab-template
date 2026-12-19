#!/usr/bin/env bash
# Run the registration-core tests against the pinned aiomanager image.
#
# The running container has a read-only rootfs, so the test is executed in a throwaway container
# with the same image and the patch files mounted where the app imports them. Nothing touches
# /app/data/aio.db — each test builds a temp SQLite database.
#
# Usage: ./test-internal-chain.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="$(grep -oE 'ghcr.io/sonicx161/aiomanager:beta@sha256:[a-f0-9]+' "$HERE/../../compose.yaml" | head -1)"
[ -n "$IMAGE" ] || { echo "FAIL: cannot read the aiomanager image pin"; exit 1; }

docker run --rm --entrypoint /nodejs/bin/node \
    -v "$HERE/internal-chain-core.js:/app/server/routes/internal-chain-core.js:ro" \
    -v "$HERE/internal-chain.test.js:/app/server/routes/internal-chain.test.js:ro" \
    -v "$HERE/one-active.js:/app/server/autopilot/one-active.js:ro" \
    "$IMAGE" --test /app/server/routes/internal-chain.test.js
