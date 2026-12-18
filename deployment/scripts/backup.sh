#!/usr/bin/env bash
# Back up PostgreSQL (logical dump) and the object store volume. Run from the repository root:
#   sudo ./deployment/scripts/backup.sh [backup-dir]       (default: BACKUP_DIR, else ./backups; keeps the newest 14)
# Each night writes a full dump (postgres-<stamp>.dump + SHA256SUMS-<stamp>) and a snapshot of the object store in a
# restic repository beside it (restic-objects/). The object store grows by the day's screenshots and pages, which are
# kept 180 days (24.8 GB on 2026-12-17, ~200 GB at full length); restic stores only what changed since the last
# snapshot, so a night writes about a day's worth and every snapshot can still be restored on its own.
#   * BACKUP_DIR on another disk (the nightly timer: the backup disk) keeps the system disk free of them, and
#     BACKUP_REQUIRE_MOUNT names the mount point that must be there first: an unmounted disk leaves an empty directory
#     on the system disk, which must never fill by mistake.
#   * KEEP dumps (14) and KEEP_OBJECTS object-store snapshots (default KEEP) stay; the off-site copy keeps the longer
#     history (14 daily, 8 weekly, 12 monthly).
#   * BACKUP_COPY_TO copies each dump to further disks (KEEP there, while the source keeps KEEP_LOCAL, 3) and mirrors
#     the repository; BACKUP_COPY_OPTIONAL to spares (a USB stick: KEEP_OPTIONAL dumps, 3; KEEP_OPTIONAL_OBJECTS 0
#     copies the dump only, anything else mirrors the repository too).
# The repository has no password (restic --insecure-no-password): it sits beside the dumps, which are not encrypted
# either, in a directory only root can read; the off-site copy is the encrypted one.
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

# Written under a dot-name and renamed once checked: a failed run must leave nothing that retention counts as a backup.
DUMP_TMP="$DIR/.postgres-$STAMP.tmp"
trap 'rm -f "$DUMP_TMP"' EXIT

echo "-> PostgreSQL dump"
"${DC[@]}" exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --compress=6' \
  > "$DUMP_TMP"
test -s "$DUMP_TMP"
"${DC[@]}" exec -T postgres pg_restore --list < "$DUMP_TMP" > /dev/null  # reads the whole table of contents
mv "$DUMP_TMP" "$DIR/postgres-$STAMP.dump"
(cd "$DIR" && sha256sum "postgres-$STAMP.dump" > "SHA256SUMS-$STAMP")

VOLUME="cat-egory_objectdata"  # compose project name is fixed in docker-compose.yml
RESTIC_IMAGE="restic/restic:0.19.1@sha256:136600b6ff6843d61d355f7f71f460a166429f35de6fd11b568fece3c9a4d510"  # = offsite-backup.sh
REPO="$DIR/restic-objects"
local_restic() {  # local_restic <repository dir> <restic args...>; no network, the volume read-only at /objects
  local repo; repo="$(cd "$1" && pwd)"; shift
  docker run --rm --network none --hostname cat-egory -v "$repo":/repo -v "$VOLUME":/objects:ro "$RESTIC_IMAGE" \
    --repo /repo --insecure-no-password --no-cache "$@"
}

echo "-> object store (screenshots, HTML, feeds): only what changed"
mkdir -p "$REPO"
[ -f "$REPO/config" ] || local_restic "$REPO" init
# The same path in every snapshot (/objects), so restic compares each file with the last snapshot and skips it unchanged.
local_restic "$REPO" backup --host cat-egory --tag nightly --tag "dump-$STAMP" /objects
local_restic "$REPO" forget --host cat-egory --tag nightly --keep-last "$KEEP_OBJECTS" --prune
local_restic "$REPO" check --read-data-subset 5%  # the structure, and 5 % of the data read back

prune() {  # in $1 the newest $2 dumps (with their checksum files) stay
  local prefix
  for prefix in postgres- SHA256SUMS-; do
    ls -1t "$1"/"$prefix"* 2>/dev/null | tail -n +$(($2 + 1)) | xargs -r rm --
  done
}
if [ -n "${BACKUP_COPY_TO:-}" ]; then prune "$DIR" "$KEEP_LOCAL"; else prune "$DIR" "$KEEP"; fi

copy_to() {  # copy this dump to $1 (on a mounted disk), verify it there, keep the newest $2; $3 >= 1 mirrors the repository
  local dest="$1" keep="$2" objects="$3"
  # An unmounted disk leaves an empty directory on the system disk: never fill that by mistake.
  mountpoint -q "$(dirname "$dest")" || { echo "not mounted: $(dirname "$dest")" >&2; return 1; }
  mkdir -p "$dest"
  rsync -t "$DIR/postgres-$STAMP.dump" "$DIR/SHA256SUMS-$STAMP" "$dest/" || return 1
  (cd "$dest" && sha256sum --check --quiet "SHA256SUMS-$STAMP") || return 1
  prune "$dest" "$keep"
  if [ "$objects" -ge 1 ]; then
    # restic never changes a file once written, so the mirror copies only the night's new files
    rsync -a --delete "$REPO/" "$dest/restic-objects/" || return 1
    local_restic "$dest/restic-objects" check || return 1
  fi
  echo "-> copied to $dest"
}

# BACKUP_COPY_TO must work: a failure ends the run without the heartbeat, so BackupStale fires.
# BACKUP_COPY_OPTIONAL is a spare (a removed USB stick is only a warning) and keeps fewer sets.
for dest in ${BACKUP_COPY_TO:-}; do
  copy_to "$dest" "$KEEP" "$KEEP_OBJECTS" || { echo "error: copy to $dest failed" >&2; exit 1; }
done
for dest in ${BACKUP_COPY_OPTIONAL:-}; do
  copy_to "$dest" "${KEEP_OPTIONAL:-3}" "${KEEP_OPTIONAL_OBJECTS:-1}" \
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
