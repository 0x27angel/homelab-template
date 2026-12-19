#!/usr/bin/env bash
# Drift guard: the running container's prowlarr.py must be byte-identical to
# the patch source. Compares live container -> patch source (never a recorded
# baseline), so it stays green across legitimate rebuilds.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
container=${1:-comet}
target=/app/comet/scrapers/prowlarr.py
src="$here/prowlarr.py"

want=$(sha256sum "$src" | cut -d' ' -f1)
got=$(docker exec "$container" sha256sum "$target" | cut -d' ' -f1)

if [ "$want" != "$got" ]; then
    echo "DRIFT: $container:$target != $src" >&2
    echo "  live  $got" >&2
    echo "  patch $want" >&2
    echo "rebuild: docker build -t comet-patched:<new-tag> $here" >&2
    echo "then bump the image tag in docker/compose/streaming/compose.yaml" >&2
    exit 1
fi

echo "ok: $container:$target matches $src ($want)"
