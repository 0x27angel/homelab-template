#!/usr/bin/env bash
# Guards the baked AIOManager image (docker/compose/streaming/compose.yaml runs
# `aiomanager:2.1.0-ownN`, built by ./Dockerfile from the files in this directory).
#
# Why this exists: the image is local, but it is built FROM a moving upstream tag. If the tag is
# re-pointed, re-pulled under the same name, or rebuilt without our COPYs, the running image
# silently carries upstream's files instead of our patches — and autopilot multi-chain failover
# (#92) plus the ADR 027/028 registration endpoint go with it. The check is therefore "does the
# image match these sources", not "does it match a recorded baseline": a baseline file only ever
# records the moment it was written, which is how the 2026-09-25 overlay aged into a stale copy.
#
# Exit 0 = every copied file in the image is byte-identical to its source here.
# Exit 1 = drift (rebuilt from something else, or a patch edited without a rebuild).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${AIOMANAGER_IMAGE:-$(python3 - <<'PY'
import re, pathlib
p = pathlib.Path('./compose.yaml')
if not p.exists():
    p = pathlib.Path('/compose/streaming/compose.yaml')
m = re.search(r'^\s+image:\s*(\S*aiomanager\S*)$', p.read_text(), re.M)
print(m.group(1) if m else '')
PY
)}"

[ -n "$IMAGE" ] || { echo "FAIL: cannot read the aiomanager image pin from compose.yaml"; exit 1; }

# The image ships no shell/coreutils (node-only), so hash with the runtime that is there.
# Retry: a transient `docker run` failure returns an empty string, and empty used to be
# indistinguishable from real drift -- the nightly alarm fired twice (2026-11-29, 11-30)
# on a byte-identical image. Now empty after three attempts is its own UNREADABLE verdict.
img_hash() {
    local out attempt errf last_err=""
    errf=$(mktemp)
    for attempt in 1 2 3; do
        out=$(docker run --rm --entrypoint /nodejs/bin/node "$IMAGE" \
            -e "const c=require('crypto'),f=require('fs');try{process.stdout.write(c.createHash('sha256').update(f.readFileSync(process.argv[1])).digest('hex'))}catch(e){process.stdout.write('MISSING')}" "$1" 2>"$errf")
        if [ -n "$out" ]; then rm -f "$errf"; printf '%s' "$out"; return; fi
        last_err=$(head -3 "$errf" 2>/dev/null | tr '\n' ' ')
        sleep 1
    done
    rm -f "$errf"
    [ -n "$last_err" ] && printf 'img_hash: docker said: %s\n' "$last_err" >&2
    printf 'UNREADABLE'
}

status=0
check() { # $1 = source path here, $2 = container path
    local want got
    want=$(sha256sum "$1" 2>/dev/null | cut -d' ' -f1)
    if [ -z "$want" ]; then
        printf 'FAIL  cannot hash %s (sha256sum unavailable?)\n' "$1"
        status=1
        return
    fi
    got=$(img_hash "$2")
    if [ "$got" = "$want" ]; then
        printf 'ok    %s matches %s\n' "$2" "${1#"$HERE"/}"
    elif [ "$got" = "UNREADABLE" ]; then
        printf 'UNREADABLE %s\n      could not read it in three attempts (docker run failing?) -- this is NOT a drift verdict\n' "$2"
        status=2
    else
        printf 'DRIFT %s\n      source   %s\n      image    %s\n' "$2" "$want" "$got"
        status=1
    fi
}

# Mirrors the COPY lines in ./Dockerfile. Keep the two in step.
check "$HERE/auth.js"                   /app/server/auth.js
check "$HERE/internal-chain.js"         /app/server/routes/internal-chain.js
check "$HERE/internal-chain-core.js"    /app/server/routes/internal-chain-core.js
check "$HERE/internal-chain-account.js" /app/server/routes/internal-chain-account.js
check "$HERE/internal-chain-blob.js"    /app/server/routes/internal-chain-blob.js
check "$HERE/internal-chain-list.js"    /app/server/routes/internal-chain-list.js
check "$HERE/sync-blob.js"              /app/server/routes/sync-blob.js
for f in "$HERE"/scripts/*; do
    [ -f "$f" ] || continue
    check "$f" "/app/server/scripts/$(basename "$f")"
done

if [ "$status" -eq 1 ]; then
    echo
    echo "The running image does not match these patch sources. Rebuild it:"
    echo "  docker build -t aiomanager:<new tag> \"$HERE\""
    echo "then point compose.yaml at the new tag and 'docker compose up -d --no-deps aiomanager'."
elif [ "$status" -eq 2 ]; then
    echo
    echo "Could not read one or more files out of the image. This is an infrastructure"
    echo "failure (docker run), not evidence of drift -- re-run before rebuilding."
fi
exit "$status"
