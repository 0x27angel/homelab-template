#!/usr/bin/env bash
# pre-backup-secrets.sh — capture small, non-database items that restic cannot read
#
# WHY THIS EXISTS
#   restic runs as uid 1000 inside the zerobyte container. The postgres/mariadb
#   datadirs are mode 700 owned by other uids, so restic logs `permission denied`
#   and skips them — that is BY DESIGN and the dump files from db-dump.sh are the
#   real protection (see docs/runbooks/backup.md).
#   But a handful of SMALL, non-database items are also unreadable to uid 1000 and
#   therefore ended up in NO snapshot at all:
#     - forgejo  /data/ssh                       ssh_host_*_key   root:root 600
#     - crowdsec /var/lib/crowdsec/data/fingerprint_dumps  root:docker 700
#     - scrutiny  /opt/scrutiny/influxdb         engine/, wal/, influxd.bolt  root:docker 700
#   (sunshine's TLS credentials were the third until the stack was retired with
#   the retro console on 2026-09-20 - ADR 017.)
#   None of these is irreplaceable, but losing them is avoidable friction: Forgejo
#   regenerates its SSH host keys, which makes every git client warn and breaks
#   pinned host keys.
#
#   ONE ITEM HERE IS NOT A PERMISSIONS CASE — it is a location case:
#     - ps5-gateway /var/lib/ps5-gateway  (NixOS systemd unit, NOT a container)
#   Its files are mode 0600 owner:users, so uid 1000 can already read them. The
#   problem is that /var/lib is inside no zerobyte mount, so no schedule can reach
#   them at all. The copy is written into docker/data/ps5-gateway/, which the
#   `App data + DB dumps` schedule already includes. Read it with a plain host tar,
#   not `docker exec -u 0` — there is no container to exec into.
#
# HOW
#   Read through `docker exec -u 0 <container>` — the container's own root — and
#   stream the tar to the host, which gzips it (the containers have no gzip).
#   This is the same shape db-dump.sh already uses to reach the database engines,
#   and it keeps the copies inside the tree the snapshot captures.
#   For host paths (`copy_host_tree`) the tar simply runs as the invoking user,
#   which already owns the source — no container and no privilege hop.
#
#   Output: docker/data/<app>/pre-backup-secrets/<name>.tar.gz  (mode 0640)
#
# Silent on success when driven from db-dump.sh (its stdout is forwarded only on
# failure). Exit non-zero if any copy failed.

set -euo pipefail

BACKUP_BASE="/opt/docker/data"
LOG_PREFIX="[pre-backup-secrets]"
FAILED=0
ERRLOG="$(mktemp /tmp/pre-backup-secrets-err-XXXXXX)"
trap 'rm -f "$ERRLOG"' EXIT

log() { echo "$LOG_PREFIX $(date '+%H:%M:%S') $*"; }

copy_tree() {
  local container="$1" src="$2" outdir="$3" outfile="$4" label="$5"
  local out="$outdir/$outfile"

  if ! docker inspect "$container" >/dev/null 2>&1; then
    log "SKIP $label ($container not present)"
    return 0
  fi

  mkdir -p "$outdir"
  if docker exec -u 0 "$container" tar -C "$src" -cf - . 2>>"$ERRLOG" | gzip > "$out"; then
    # Count real entries (ignore the "./" root entry). An empty source directory
    # produces a valid but useless 92-byte archive — do not leave that in the
    # backup as noise.
    entries=$(tar -tzf "$out" 2>/dev/null | grep -vc '^\./$' || true)
    if [ "${entries:-0}" -eq 0 ]; then
      log "  SKIP $label (source directory is empty)"
      rm -f "$out"
      return 0
    fi
    log "  OK $label -> $out ($(du -h "$out" | cut -f1), $entries entries)"
  else
    log "  FAILED $label"
    FAILED=$((FAILED+1))
    rm -f "$out"
  fi
  # uid 1000 (owner) and gid 1000/docker can read; nobody else. restic runs 1000:1000.
  chmod 0640 "$out" 2>/dev/null || true
}

# copy_host_tree — same contract as copy_tree, for a path on the HOST rather than
# inside a container. Used when the gap is that the tree lives outside every
# zerobyte bind mount, not that restic is denied it. Extra tar options go in $5+.
copy_host_tree() {
  local src="$1" outdir="$2" outfile="$3" label="$4"
  shift 4
  local out="$outdir/$outfile"

  if [ ! -d "$src" ]; then
    log "SKIP $label ($src not present)"
    return 0
  fi

  mkdir -p "$outdir"
  if tar -C "$src" "$@" -cf - . 2>>"$ERRLOG" | gzip > "$out"; then
    entries=$(tar -tzf "$out" 2>/dev/null | grep -vc '^\./$' || true)
    if [ "${entries:-0}" -eq 0 ]; then
      log "  SKIP $label (source directory is empty)"
      rm -f "$out"
      return 0
    fi
    log "  OK $label -> $out ($(du -h "$out" | cut -f1), $entries entries)"
  else
    log "  FAILED $label"
    FAILED=$((FAILED+1))
    rm -f "$out"
  fi
  chmod 0640 "$out" 2>/dev/null || true
}

copy_tree forgejo /data/ssh \
  "$BACKUP_BASE/forgejo/pre-backup-secrets" \
  forgejo-ssh-host-keys.tar.gz "forgejo ssh host keys"

copy_tree crowdsec-engine /var/lib/crowdsec/data/fingerprint_dumps \
  "$BACKUP_BASE/crowdsec/pre-backup-secrets" \
  crowdsec-fingerprint-dumps.tar.gz "crowdsec fingerprint dumps"

# scrutiny's bundled InfluxDB v2 (SMART history) — root:docker 700 on engine/, wal/ and
# influxd.bolt, so restic (uid 1000) skips the whole engine and influxd is the ONLY thing
# that holds it: there is no SQL dump path for it and no `influx` CLI in the omnibus image
# (`influxd` only), so the v2 `backup` API is not reachable from inside the container.
# A hot tar is therefore the protection, and it is a COPY, not a live-file permission change.
# ponytail: hot copy is crash-consistent, not transactional — a restore may lose the points
# written during the tar. Upgrade path: `influx backup` over HTTP with a root token if the
# SMART history ever needs a byte-exact recovery point.
copy_tree scrutiny /opt/scrutiny/influxdb \
  "$BACKUP_BASE/scrutiny/pre-backup-secrets" \
  scrutiny-influxdb.tar.gz "scrutiny influxdb (SMART history)"

# ps5-gateway — the tsnet node identity for the PS5 Remote Play share (ADR 038).
# After the one-shot tailnet auth key was spent, this directory IS the credential:
#   tailscaled.state    the node key — lose it and the node is gone for good
#   profile-data/       the netmap cache, rebuilt on reconnect
#   tailscaled.log.conf the log-collection ids (uploaded tooling, not recovery data)
# Losing it means a new tailnet node, a fresh auth key and re-sharing to every
# friend, so it is worth the ~2 KB it costs in the tree. Log files are excluded: they are empty
# now but grow, and they are diagnostics rather than a recovery point.
# ponytail: this is a hot tar of a LIVE state dir — crash-consistent, not
# transactional. tsnet rewrites the state file on change, so a restore may be
# seconds stale; for a node key that costs one re-login, not the node.
# Local disk only, by design: the `App data + DB dumps · nightly` schedule owns
# docker/data, and the offsite schedule excludes `**/docker/data/**` — if the host
# is gone so is the gateway, so this is a rollback aid, not a DR copy.
copy_host_tree /var/lib/ps5-gateway \
  "$BACKUP_BASE/ps5-gateway/pre-backup-secrets" \
  ps5-gateway-tailnet-state.tar.gz "ps5-gateway tailnet node state" \
  --exclude='./tailscaled.log*.txt'

if [ "$FAILED" -gt 0 ]; then
  log "Done. $FAILED copy step(s) FAILED. Errors:"
  tail -20 "$ERRLOG" | sed 's/^/    /'
  exit 1
fi
log "Done. All readable secret copies written."
