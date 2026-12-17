#!/usr/bin/env bash
# Back up PostgreSQL (logical dump) and the object store volume. Run from the repository root:
#   sudo ./deployment/scripts/backup.sh [backup-dir]       (default: BACKUP_DIR, else ./backups; keeps the newest 14)
# Each set is a full dump plus the whole object store as one archive (7.7 GB on 2026-11-27, 24.8 GB on 2026-12-17,
# growing by the day's screenshots and pages, which are kept 180 days), so where the sets are written matters:
#   * BACKUP_DIR on another disk (the nightly timer: the backup disk) keeps the system disk free of them, and
#     BACKUP_REQUIRE_MOUNT names the mount point that must be there first: an unmounted disk leaves an empty directory
#     on the system disk, which must never fill by mistake.
#   * KEEP dumps (14) and KEEP_OBJECTS object archives (default KEEP) stay: the dumps are small, the archives are not,
#     and the off-site copy keeps the object store's history (14 daily, 8 weekly, 12 monthly) anyway.
#   * BACKUP_COPY_TO copies each set to further disks (KEEP / KEEP_OBJECTS there, while the source keeps KEEP_LOCAL,
#     3); BACKUP_COPY_OPTIONAL to spares (a USB stick: KEEP_OPTIONAL dumps, 3, and KEEP_OPTIONAL_OBJECTS archives,
#     default the same; 0 copies the dump only).
# Restore: see deployment/scripts/restore.sh and documentation/OPERATIONS.md.
set -euo pipefail
cd "$(dirname "$0")/../.."
DIR="${1:-${BACKUP_DIR:-./backups}}"
KEEP="${KEEP:-14}"
KEEP_OBJECTS="${KEEP_OBJECTS:-$KEEP}"
KEEP_LOCAL="${KEEP_LOCAL:-$([ -n "${BACKUP_COPY_TO:-}" ] && echo 3 || echo "$KEEP")}"
for n in "$KEEP" "$KEEP_OBJECTS" "$KEEP_LOCAL"; do
  [[ "$n" =~ ^[0-9]+$ ]] && [ "$n" -ge 1 ] || { echo "KEEP, KEEP_OBJECTS and KEEP_LOCAL take a number >= 1" >&2; exit 2; }
done
if [ -n "${BACKUP_REQUIRE_MOUNT:-}" ]; then
  # No heartbeat on this exit, so BackupStale fires: better a missed night than a full system disk.
  mountpoint -q "$BACKUP_REQUIRE_MOUNT" || { echo "error: not mounted: $BACKUP_REQUIRE_MOUNT" >&2; exit 1; }
fi
DC=(docker compose -f deployment/docker-compose.yml --env-file .env)
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$DIR"

# Written under dot-names and renamed once checked: a failed run must leave nothing that retention counts as a backup.
DUMP_TMP="$DIR/.postgres-$STAMP.tmp"
OBJECTS_TMP="$DIR/.objects-$STAMP.tmp"
trap 'rm -f "$DUMP_TMP" "$OBJECTS_TMP"' EXIT

echo "-> PostgreSQL dump"
"${DC[@]}" exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --compress=6' \
  > "$DUMP_TMP"
test -s "$DUMP_TMP"
"${DC[@]}" exec -T postgres pg_restore --list < "$DUMP_TMP" > /dev/null  # reads the whole table of contents

echo "-> object store (screenshots, HTML, feeds)"
VOLUME="cat-egory_objectdata"  # compose project name is fixed in docker-compose.yml
docker run --rm -v "$VOLUME":/data:ro -v "$(cd "$DIR" && pwd)":/backup alpine:3.22 \
  tar -C /data -czf "/backup/.objects-$STAMP.tmp" .
gzip -t "$OBJECTS_TMP"

mv "$DUMP_TMP" "$DIR/postgres-$STAMP.dump"
mv "$OBJECTS_TMP" "$DIR/objects-$STAMP.tar.gz"

(cd "$DIR" && sha256sum "postgres-$STAMP.dump" "objects-$STAMP.tar.gz" > "SHA256SUMS-$STAMP")

prune() {  # in $1 the newest $2 dumps (with their checksum files) and the newest $3 object archives stay
  local prefix
  for prefix in postgres- SHA256SUMS-; do
    ls -1t "$1"/"$prefix"* 2>/dev/null | tail -n +$(($2 + 1)) | xargs -r rm --
  done
  ls -1t "$1"/objects-* 2>/dev/null | tail -n +$(($3 + 1)) | xargs -r rm --
}
# the source keeps the same number of each when nothing is copied anywhere else
if [ -n "${BACKUP_COPY_TO:-}" ]; then prune "$DIR" "$KEEP_LOCAL" "$KEEP_LOCAL"; else prune "$DIR" "$KEEP" "$KEEP_OBJECTS"; fi

copy_to() {  # copy this backup to $1 (on a mounted disk), verify it there, keep the newest $2 dumps and $3 archives
  local dest="$1" keep="$2" keep_objects="$3" files=("$DIR/postgres-$STAMP.dump" "$DIR/SHA256SUMS-$STAMP")
  # An unmounted disk leaves an empty directory on the system disk: never fill that by mistake.
  mountpoint -q "$(dirname "$dest")" || { echo "not mounted: $(dirname "$dest")" >&2; return 1; }
  mkdir -p "$dest"
  # with no archive kept there (a small USB stick), the dump alone is copied
  [ "$keep_objects" -ge 1 ] && files+=("$DIR/objects-$STAMP.tar.gz")
  rsync -t "${files[@]}" "$dest/" || return 1
  # Checks every file that was copied; an archive left out on purpose is the only one allowed to be missing.
  test -s "$dest/postgres-$STAMP.dump" || return 1
  (cd "$dest" && sha256sum --check --quiet --ignore-missing "SHA256SUMS-$STAMP") || return 1
  prune "$dest" "$keep" "$keep_objects"
  echo "-> copied to $dest"
}

# BACKUP_COPY_TO must work: a failure ends the run without the heartbeat, so BackupStale fires.
# BACKUP_COPY_OPTIONAL is a spare (a removed USB stick is only a warning) and keeps fewer sets.
for dest in ${BACKUP_COPY_TO:-}; do
  copy_to "$dest" "$KEEP" "$KEEP_OBJECTS" || { echo "error: copy to $dest failed" >&2; exit 1; }
done
for dest in ${BACKUP_COPY_OPTIONAL:-}; do
  copy_to "$dest" "${KEEP_OPTIONAL:-3}" "${KEEP_OPTIONAL_OBJECTS:-${KEEP_OPTIONAL:-3}}" \
    || echo "warning: optional copy to $dest failed" >&2
done

# Seen by the BackupStale alert. A backup that succeeded stays a success if this one line fails.
"${DC[@]}" exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli hset category:task-heartbeat backup.nightly "$(date +%s)"' \
  > /dev/null || echo "warning: could not record the backup heartbeat" >&2

# Encrypted copy away from this machine, once set up (offsite-backup.sh init). Its own heartbeat and alert
# (OffsiteBackupStale): a provider outage must not mark the local backup as failed.
if [ -f "${OFFSITE_CONF:-/etc/cat-egory/offsite.env}" ]; then
  ./deployment/scripts/offsite-backup.sh backup "$DIR" || echo "warning: off-site copy failed" >&2
fi
echo "done: $DIR/*-$STAMP*"
