# Comet with a bounded Prowlarr grab fan-out (Forgejo #224)
#
# Upstream fires one .torrent grab per downloadUrl-only Prowlarr result inside
# one unbounded asyncio.gather. Prowlarr serialises that leg (1.7 s single /
# 4.7 s at 4-way / 9.0 s at 8-way / 17 s at 16-way), so a 50-result title query
# is ~85 s of grab work and the tail times out. This image is the pinned digest
# plus one patched file.
#
# Rebuild:
#   docker build -t comet-patched:2026-11-24 \
#     ./patches/comet
# Swap: set the compose image to the tag above, then
#   docker compose -f docker/compose/streaming/compose.yaml up -d --no-deps comet
# Rollback: restore the previous compose.yaml revision (image + mounts together).
#
# Comet is in ops/docker-update-policy.yaml holds: — a locally-built tag is
# invisible to the nightly update lane; the only update path is
# edit patch -> build -> check-drift.sh -> bump tag in compose -> up -d --no-deps.
FROM ghcr.io/g0ldyy/comet:latest@sha256:dca62133336e02784d02aaad861381820674d1c8e3e98a03797610b81ee4defe

COPY prowlarr.py /app/comet/scrapers/prowlarr.py

# Syntax gate in the image's own interpreter. py_compile writes __pycache__;
# remove it so the runtime tree is byte-identical to the patch source.
RUN python -m py_compile /app/comet/scrapers/prowlarr.py \
    && rm -rf /app/comet/scrapers/__pycache__/prowlarr*.pyc
