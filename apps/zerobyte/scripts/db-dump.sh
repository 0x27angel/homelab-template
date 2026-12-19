#!/usr/bin/env bash
# db-dump.sh — Pre-backup database dump script
# Run this before restic backups to capture consistent DB snapshots.
# Place in: docker/compose/zerobyte/scripts/db-dump.sh
# Reference from Zerobyte UI as pre-backup hook.

set -euo pipefail

BACKUP_BASE="/opt/docker/data"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_PREFIX="[db-dump]"
FAILED_DUMPS=0
ERRLOG="$(mktemp /tmp/db-dump-err-XXXXXX)"
trap 'rm -f "$ERRLOG"' EXIT

log() { echo "$LOG_PREFIX $(date '+%H:%M:%S') $*"; }

# ─── PostgreSQL containers ───────────────────────────────────────────
declare -A PG_CONTAINERS=(
  ["immich-db"]="immich"
  ["sparkyfitness-db"]="sparky"
  ["bookorbit-db"]="bookorbit"
  ["umami-db"]="umami"
  ["medikeep-db"]="medapp"
  ["comet-postgres"]="comet"
  ["firecrawl-nuq-postgres"]="postgres"
  ["hindsight-postgres"]="hindsight"

  ["forgejo-db"]="forgejo")

for container in "${!PG_CONTAINERS[@]}"; do
  user="${PG_CONTAINERS[$container]}"
  app_dir=$(echo "$container" | sed 's/-db$//' | sed 's/-postgres$//')
  dump_dir="$BACKUP_BASE/$app_dir"

  if ! docker inspect "$container" >/dev/null 2>&1; then
    log "SKIP $container (not running)"
    continue
  fi

  mkdir -p "$dump_dir"
  dump_file="$dump_dir/pre-backup-dump.sql.gz"

  log "Dumping PostgreSQL: $container (user=$user) → $dump_file"
  if docker exec "$container" pg_dumpall -U "$user" 2>>"$ERRLOG" | gzip > "$dump_file"; then
    size=$(du -h "$dump_file" | cut -f1)
    log "  OK ($size)"
  else
    log "  FAILED: $container"
    FAILED_DUMPS=$((FAILED_DUMPS+1))
    rm -f "$dump_file"
  fi
done

# ─── Penpot PostgreSQL ───────────────────────────────────────────────
# Container name is penpot-penpot-postgres-1 (compose project prefix + -1 suffix),
# so it matches neither the -db nor the -postgres convention above and the map
# loop cannot derive its dump dir. restic (uid 1000) also cannot read its pgdata,
# so without this dump penpot's database would be in no backup at all (2026-11-07).
PENPOT_DB="penpot-penpot-postgres-1"
if docker inspect "$PENPOT_DB" >/dev/null 2>&1; then
  mkdir -p "$BACKUP_BASE/penpot"
  dump_file="$BACKUP_BASE/penpot/pre-backup-dump.sql.gz"
  log "Dumping PostgreSQL: $PENPOT_DB → $dump_file"
  if docker exec "$PENPOT_DB" sh -c 'pg_dumpall -U "$POSTGRES_USER"' 2>>"$ERRLOG" | gzip > "$dump_file"; then
    log "  OK ($(du -h "$dump_file" | cut -f1))"
  else
    log "  FAILED: $PENPOT_DB"
    FAILED_DUMPS=$((FAILED_DUMPS+1))
    rm -f "$dump_file"
  fi
else
  log "SKIP $PENPOT_DB (not running)"
fi

# ─── MariaDB containers ─────────────────────────────────────────────
declare -A MARIA_CONTAINERS=(
  ["monicaclassic-db"]="monicaclassic"
  ["romm-db"]="romm"
)

for container in "${!MARIA_CONTAINERS[@]}"; do
  db="${MARIA_CONTAINERS[$container]}"
  app_dir=$(echo "$container" | sed 's/-db$//')
  dump_dir="$BACKUP_BASE/$app_dir"

  if ! docker inspect "$container" >/dev/null 2>&1; then
    log "SKIP $container (not running)"
    continue
  fi

  mkdir -p "$dump_dir"
  dump_file="$dump_dir/pre-backup-dump.sql.gz"

  log "Dumping MariaDB: $container → $dump_file"
  # MARIADB_ROOT_PASSWORD is what the official mariadb image consumes; MYSQL_ROOT_PASSWORD
  # is the older name some stacks still set. Try both rather than requiring a rename.
  if docker exec "$container" sh -c 'mariadb-dump --all-databases --single-transaction -u root -p"${MARIADB_ROOT_PASSWORD:-$MYSQL_ROOT_PASSWORD}"' 2>>"$ERRLOG" | gzip > "$dump_file"; then
    size=$(du -h "$dump_file" | cut -f1)
    log "  OK ($size)"
  else
    log "  FAILED: $container"
    FAILED_DUMPS=$((FAILED_DUMPS+1))
    rm -f "$dump_file"
  fi
done

# ─── MySQL containers ───────────────────────────────────────────────
declare -A MYSQL_CONTAINERS=(
  ["pricebuddy-db"]="pricebuddy"
)

for container in "${!MYSQL_CONTAINERS[@]}"; do
  db="${MYSQL_CONTAINERS[$container]}"
  app_dir=$(echo "$container" | sed 's/-db$//')
  dump_dir="$BACKUP_BASE/$app_dir"

  if ! docker inspect "$container" >/dev/null 2>&1; then
    log "SKIP $container (not running)"
    continue
  fi

  mkdir -p "$dump_dir"
  dump_file="$dump_dir/pre-backup-dump.sql.gz"

  log "Dumping MySQL: $container → $dump_file"
  if docker exec "$container" sh -c 'mysqldump --all-databases --single-transaction -u root -p"$MYSQL_ROOT_PASSWORD"' 2>>"$ERRLOG" | gzip > "$dump_file"; then
    size=$(du -h "$dump_file" | cut -f1)
    log "  OK ($size)"
  else
    log "  FAILED: $container"
    FAILED_DUMPS=$((FAILED_DUMPS+1))
    rm -f "$dump_file"
  fi
done

# ─── Single-container apps with an embedded database ────────────────
# Some apps run their database engine INSIDE the app container (no separate
# -db container), so the datadir is unreadable to restic and a dump like this
# is the ONLY protection for that database. A map keyed on container *names*
# never sees such a case — add the container here when one appears.
# The map's value is the database name; credentials come from the container's
# own env (MYSQL_USER / MYSQL_PASSWORD), the same route the app uses.
# db-dump-check.py parses this array like the others; do not rename without it.
# Empty since 2026-10-09 (AzuraCast retired, its only member).
declare -A EMBEDDED_MARIA_CONTAINERS=()

for container in "${!EMBEDDED_MARIA_CONTAINERS[@]}"; do
  db="${EMBEDDED_MARIA_CONTAINERS[$container]}"
  app_dir=$(echo "$container" | sed 's/-db$//')
  dump_dir="$BACKUP_BASE/$app_dir"

  if ! docker inspect "$container" >/dev/null 2>&1; then
    log "SKIP $container (not running)"
    continue
  fi

  mkdir -p "$dump_dir"
  dump_file="$dump_dir/pre-backup-dump.sql.gz"

  log "Dumping MariaDB (embedded): $container → $dump_file"
  if docker exec -e DUMP_DB="$db" "$container" sh -c 'mariadb-dump --single-transaction -u "$MYSQL_USER" -p"$MYSQL_PASSWORD" "$DUMP_DB"' 2>>"$ERRLOG" | gzip > "$dump_file"; then
    size=$(du -h "$dump_file" | cut -f1)
    log "  OK ($size)"
  else
    log "  FAILED: $container"
    FAILED_DUMPS=$((FAILED_DUMPS+1))
    rm -f "$dump_file"
  fi
done

# ─── Non-database items restic cannot read directly ──────────────────
# See pre-backup-secrets.sh: forgejo's SSH host keys are mode 600 owned by root,
# so restic (uid 1000) logs `permission denied` and they land in no snapshot.
# That script copies them into the backed-up tree through
# `docker exec -u 0`, the same way this one reaches the database engines.
SECRETS_SCRIPT="$(dirname "$0")/pre-backup-secrets.sh"
if [ -f "$SECRETS_SCRIPT" ]; then
  if ! bash "$SECRETS_SCRIPT" 2>>"$ERRLOG"; then
    log "  FAILED: pre-backup-secrets.sh (see errors below)"
    FAILED_DUMPS=$((FAILED_DUMPS+1))
  fi
else
  log "WARN: pre-backup-secrets.sh missing next to db-dump.sh"
fi

if [ "$FAILED_DUMPS" -gt 0 ]; then
  log "Done. $FAILED_DUMPS dump(s) FAILED. Errors:"
  tail -30 "$ERRLOG" | sed 's/^/    /'
  exit 1
fi
log "Done. All available databases dumped."
