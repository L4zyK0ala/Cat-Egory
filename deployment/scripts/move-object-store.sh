#!/usr/bin/env bash
# Move the object store (screenshots, page HTML, feeds: the `cat-egory_objectdata` volume) to another disk, so the
# system disk does not have to hold it. Run as root from the repository root:
#   sudo ./deployment/scripts/move-object-store.sh --check /mnt/yedek/cat-egory-objects   # look only, change nothing
#   sudo ./deployment/scripts/move-object-store.sh /mnt/yedek/cat-egory-objects
#
# Artefacts are kept 180 days and a day of scans adds ~1.2 GB (2026-12), so the store heads for ~200 GB: more than a
# 256 GB system disk has room for next to Docker's images and the database.
#
# The volume itself stays (its name, the compose file, backup.sh, offsite-backup.sh and restore all go on using it);
# only its data directory becomes a bind mount of the target, from /etc/fstab:
#   1. a first copy while everything runs (the long part),
#   2. `storage` stopped, a second copy of what changed meanwhile, file counts and sizes compared,
#   3. the old directory renamed to `_data.before-move`, an empty immutable directory put in its place (if the disk is
#      ever missing at boot, SeaweedFS cannot write to the system disk by mistake: storage fails instead),
#   4. the fstab line (`nofail`: a missing disk never stops the machine booting) and a Docker drop-in that starts
#      Docker after the mount when the disk is there,
#   5. `storage` started again and its health check awaited (the rest of the stack only waits a minute or two).
# A failure after step 2 puts everything back as it was and starts `storage` on the old data.
# The old copy stays on the system disk until you check the site and remove it (the script prints the command).
set -euo pipefail
cd "$(dirname "$0")/../.."

CHECK=""
if [ "${1:-}" = "--check" ]; then CHECK=1; shift; fi
TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "usage: $0 [--check] <directory on another disk>" >&2; exit 2; }
[[ "$TARGET" = /* ]] || { echo "the target must be an absolute path" >&2; exit 2; }
[[ "$TARGET" =~ ^[A-Za-z0-9/._-]+$ ]] || { echo "the target may hold letters, digits, / . _ - only (fstab)" >&2; exit 2; }
TARGET="${TARGET%/}"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 2; }

VOLUME="cat-egory_objectdata"  # compose project name is fixed in docker-compose.yml
DC=(docker compose -f deployment/docker-compose.yml --env-file .env)
FSTAB="${FSTAB:-/etc/fstab}"  # FSTAB and DROPIN can point elsewhere for a dry test
MARK="# cat-egory object store on another disk (deployment/scripts/move-object-store.sh)"
DROPIN="${DROPIN:-/etc/systemd/system/docker.service.d/20-cat-egory-object-store.conf}"

SRC="$(docker volume inspect -f '{{.Mountpoint}}' "$VOLUME")"
OLD="$SRC.before-move"
UNIT="$(systemd-escape -p --suffix=mount "$SRC")"
PARENT="$(dirname "$TARGET")"
DISK="$(findmnt -n -o TARGET --target "$PARENT")"

if mountpoint -q "$SRC"; then
  echo "already moved: $SRC is mounted from $(findmnt -n -o SOURCE --target "$SRC")"
  exit 0
fi
fail() { echo "error: $*" >&2; exit 1; }
[ -d "$PARENT" ] || fail "$PARENT does not exist"
[ "$(stat -c %d "$PARENT")" != "$(stat -c %d "$SRC")" ] || fail "$TARGET is on the same disk as $SRC"
[ "$DISK" != "/" ] || fail "$TARGET is on the root file system"
grep -qF "$SRC" "$FSTAB" && fail "$FSTAB already names $SRC: tidy it by hand first"
[ ! -e "$OLD" ] || fail "$OLD exists from an earlier attempt: look at it and remove it first"
if [ -e "$TARGET" ]; then
  [ -d "$TARGET" ] && [ -z "$(ls -A "$TARGET")" ] || fail "$TARGET exists and is not an empty directory"
fi
CONTAINER="$("${DC[@]}" ps -q storage)"
[ -n "$CONTAINER" ] || fail "the storage container is not running (make up first)"
NEED="$(du -sb "$SRC" | cut -f1)"
FREE="$(df --output=avail -B1 "$PARENT" | tail -n 1 | tr -d ' ')"
# room for today's store and a few months of growth besides
[ "$FREE" -gt $(( NEED + 50 * 1024 ** 3 )) ] || fail "$DISK has $(( FREE / 1024 ** 3 )) GiB free, the store needs $(( NEED / 1024 ** 3 )) GiB + 50"

echo "object store:  $SRC ($(( NEED / 1024 ** 2 )) MiB, $(find "$SRC" | wc -l) entries)"
echo "moves to:      $TARGET on $DISK ($(( FREE / 1024 ** 3 )) GiB free)"
echo "fstab:         $TARGET $SRC none bind,nofail,x-systemd.requires-mounts-for=$DISK 0 0"
echo "docker after:  $UNIT ($DROPIN)"
echo "old copy:      $OLD (remove it yourself once the site is checked)"
if [ -n "$CHECK" ]; then echo "check only: nothing changed"; exit 0; fi

MODE="$(stat -c %a "$SRC")"; OWNER="$(stat -c %u:%g "$SRC")"
COPY=(rsync -aHAX --numeric-ids)
echo "-> first copy while storage runs"
install -d -m "$MODE" -o "${OWNER%:*}" -g "${OWNER#*:}" "$TARGET"
"${COPY[@]}" "$SRC/" "$TARGET/"

recover() {  # undo everything after storage stopped, then start it on the old data
  trap - ERR
  echo "!! failed: putting the object store back where it was" >&2
  "${DC[@]}" stop storage || true  # it may have started on the new mount; nothing may hold the mount
  mountpoint -q "$SRC" && umount "$SRC"
  if [ -d "$OLD" ]; then
    chattr -i "$SRC" 2> /dev/null || true
    rmdir "$SRC" 2> /dev/null || true
    # never move the old data into a directory that is still there (it would land inside it)
    [ ! -e "$SRC" ] && mv "$OLD" "$SRC" || { echo "!! $SRC is still there: move $OLD back by hand" >&2; exit 1; }
  fi
  if grep -qF "$MARK" "$FSTAB"; then
    grep -vxF -e "$MARK" -e "$ENTRY" "$FSTAB" > "$FSTAB.cat-egory.tmp" && cat "$FSTAB.cat-egory.tmp" > "$FSTAB"
    rm -f "$FSTAB.cat-egory.tmp"
  fi
  rm -f "$DROPIN"
  systemctl daemon-reload
  "${DC[@]}" start storage
  echo "!! storage runs on $SRC again; the copy in $TARGET can be removed" >&2
  exit 1
}
ENTRY="$TARGET $SRC none bind,nofail,x-systemd.requires-mounts-for=$DISK 0 0"

echo "-> storage stopped for the last copy"
"${DC[@]}" stop storage
trap recover ERR
"${COPY[@]}" --delete "$SRC/" "$TARGET/"
src_count="$(find "$SRC" | wc -l)"; dst_count="$(find "$TARGET" | wc -l)"
src_bytes="$(du -sb --apparent-size "$SRC" | cut -f1)"; dst_bytes="$(du -sb --apparent-size "$TARGET" | cut -f1)"
echo "   entries $src_count -> $dst_count, bytes $src_bytes -> $dst_bytes"
[ "$src_count" -eq "$dst_count" ] && [ "$src_bytes" -eq "$dst_bytes" ] || { echo "the copy differs" >&2; false; }

echo "-> bind mount in place of the old directory"
mv "$SRC" "$OLD"
install -d -m "$MODE" -o "${OWNER%:*}" -g "${OWNER#*:}" "$SRC"
chattr +i "$SRC"  # the empty directory under the mount: nothing can write into it while the disk is missing
printf '%s\n%s\n' "$MARK" "$ENTRY" >> "$FSTAB"
install -D -m 644 /dev/stdin "$DROPIN" <<EOF
# Installed by deployment/scripts/move-object-store.sh: the object store lives on $DISK. Docker starts after the bind
# mount when the disk is there; without it (nofail) Docker still starts and only storage fails.
[Unit]
Wants=$UNIT
After=$UNIT
EOF
systemctl daemon-reload
mount "$SRC"
mountpoint -q "$SRC"
[ "$(find "$SRC" | wc -l)" -eq "$dst_count" ]

echo "-> storage started"
"${DC[@]}" start storage
for _ in $(seq 1 60); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER")" = "healthy" ] && break
  sleep 2
done
[ "$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER")" = "healthy" ]
trap - ERR

echo "done: the object store is on $DISK ($TARGET)."
echo "Check a screenshot in the admin review page, then free the system disk:"
echo "  sudo rm -rf $OLD"
