#!/usr/bin/env bash
# Run the AIOManager patch tests in an ephemeral container built from the pinned image.
#
# The tests import absolute /app/server paths and better-sqlite3, so they only resolve inside the
# image; the running container does not carry the .test.js files, and the host has neither. Doing it
# here keeps production untouched and makes the six fidelity tests runnable for the first time.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE="${COMPOSE:-./compose.yaml}"

IMAGE="${AIOMANAGER_IMAGE:-$(python3 - "$COMPOSE" <<'PY'
import re, sys, pathlib
p = pathlib.Path(sys.argv[1])
print(re.search(r'^\s+image:\s*(\S*aiomanager\S*)$', p.read_text(), re.M).group(1) if p.exists() else '')
PY
)}"
[ -n "$IMAGE" ] || { echo "FAIL: cannot read the aiomanager image pin from $COMPOSE"; exit 1; }

echo "image: $IMAGE"
docker run --rm \
    --entrypoint /nodejs/bin/node \
    -v "$HERE:/tests:ro" \
    "$IMAGE" /tests/run-node-tests.mjs
