#!/usr/bin/env bash
# Encrypted off-site copy of the nightly backup with restic (run as root from the repository root):
#   sudo ./deployment/scripts/offsite-backup.sh init                 create the password file and the repository
#   sudo ./deployment/scripts/offsite-backup.sh backup [backup-dir]  newest dump + the object store (backup.sh runs this)
#   sudo ./deployment/scripts/offsite-backup.sh snapshots
#   sudo ./deployment/scripts/offsite-backup.sh check                read back 5 % of the data
#   sudo ./deployment/scripts/offsite-backup.sh restore <snapshot|latest> <empty-dir>
#   sudo ./deployment/scripts/offsite-backup.sh rclone-config        set up the rclone remote (Google Drive, ...)
#   sudo ./deployment/scripts/offsite-backup.sh copy-old             copy every snapshot from RESTIC_REPOSITORY (the
#                                                                    old target, e.g. R2) into the rclone remote
#
# Everything is encrypted on this machine before it leaves (restic: AES-256 + Poly1305); the storage provider sees
# only ciphertext. The object store is backed up as files, so each night uploads only what changed.
# Settings: /etc/cat-egory/offsite.env (see deployment/offsite.env.example), password: /etc/cat-egory/offsite.password.
# Keep a copy of the password away from this machine: without it the off-site copy cannot be read.
#
# RCLONE_REMOTE in offsite.env (e.g. gdrive:cat-egory-backup) stores the repository through rclone instead: the
# official rclone image runs next to restic for the length of the command (`rclone serve restic`, on a network of
# its own that nothing else joins) and restic talks to it over HTTP. The restic image has no rclone of its own.
# rclone's settings, with its OAuth token, are in /etc/cat-egory/rclone/rclone.conf (root only; rclone rewrites the
# file when it refreshes the token, so it is mounted read-write).
set -euo pipefail
cd "$(dirname "$0")/../.."
CONF="${OFFSITE_CONF:-/etc/cat-egory/offsite.env}"
PASSWORD="${OFFSITE_PASSWORD_FILE:-/etc/cat-egory/offsite.password}"
IMAGE="restic/restic:0.19.1@sha256:136600b6ff6843d61d355f7f71f460a166429f35de6fd11b568fece3c9a4d510"
VOLUME="cat-egory_objectdata"   # same as backup.sh
CACHE="cat-egory-restic-cache"  # restic's local index cache: faster runs, nothing secret in it that the repo lacks
HOST="cat-egory"
RCLONE_IMAGE="rclone/rclone:1.76.0@sha256:7cbeec24a44f206067597c0368be4de90ae19a64d5113c7d1938bd737a81e466"
RCLONE_DIR="${OFFSITE_RCLONE_DIR:-/etc/cat-egory/rclone}"
RCLONE_NAME="cat-egory-offsite-rclone-$$"  # per run: the nightly backup and a manual command may overlap
NET="cat-egory-offsite"
REPO_ARGS=()  # set by start_rclone: the network and the repository address restic uses instead of RESTIC_REPOSITORY
DC=(docker compose -f deployment/docker-compose.yml --env-file .env)

private() {  # root-owned, readable by root only: the file holds a secret
  [ -f "$1" ] || { echo "missing: $1 (see documentation/OPERATIONS.md, Off-site backup)" >&2; exit 2; }
  [ "$(stat -c '%u %a' "$1")" = "0 600" ] || [ "$(stat -c '%u %a' "$1")" = "0 400" ] \
    || { echo "unsafe permissions on $1: sudo chown root:root $1 && sudo chmod 600 $1" >&2; exit 2; }
}

restic() {  # restic [extra docker args...] -- [restic args...]
  local docker_args=()
  while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do docker_args+=("$1"); shift; done
  shift
  docker run --rm --env-file "$CONF" -e RESTIC_PASSWORD_FILE=/run/restic-password \
    -v "$PASSWORD":/run/restic-password:ro -v "$CACHE":/root/.cache/restic --hostname "$HOST" \
    "${REPO_ARGS[@]}" "${docker_args[@]}" "$IMAGE" "$@"
}

remote() {  # RCLONE_REMOTE from offsite.env, or nothing (no secret in it: the token is in rclone.conf)
  sed -n 's/^RCLONE_REMOTE=//p' "$CONF" | tail -n 1
}

stop_rclone() {
  docker stop "$RCLONE_NAME" > /dev/null 2>&1 || true
}

start_rclone() {  # only when RCLONE_REMOTE is set; stopped again when this script ends
  local target; target="$(remote)"
  [ -n "$target" ] || return 0
  private "$RCLONE_DIR/rclone.conf"
  docker network inspect "$NET" > /dev/null 2>&1 || docker network create "$NET" > /dev/null
  trap stop_rclone EXIT
  docker run -d --rm --name "$RCLONE_NAME" --network "$NET" -v "$RCLONE_DIR":/config/rclone "$RCLONE_IMAGE" \
    serve restic --addr :8000 "$target" > /dev/null
  for _ in $(seq 60); do
    docker logs "$RCLONE_NAME" 2>&1 | grep -q "Serving restic REST API" && break
    docker inspect "$RCLONE_NAME" > /dev/null 2>&1 || { echo "rclone stopped; check $RCLONE_DIR/rclone.conf" >&2; exit 1; }
    sleep 0.5
  done
  REPO_ARGS=(--network "$NET" -e "RESTIC_REPOSITORY=rest:http://$RCLONE_NAME:8000/")
}

cmd="${1:-backup}"
case "$cmd" in
  init)
    install -d -m 700 -o root -g root "$(dirname "$PASSWORD")"
    if [ ! -f "$PASSWORD" ]; then
      (umask 077 && head -c 32 /dev/urandom | base64 > "$PASSWORD")
      echo "-> new password in $PASSWORD. Copy it into your password manager now (sudo cat $PASSWORD)."
    fi
    private "$CONF"; private "$PASSWORD"
    start_rclone
    restic -- init
    ;;
  backup)
    private "$CONF"; private "$PASSWORD"
    start_rclone
    DIR="${2:-./backups}"
    DUMP="$(ls -1t "$DIR"/postgres-*.dump | head -n 1)"
    STAMP="$(basename "$DUMP" .dump)"; STAMP="${STAMP#postgres-}"
    (cd "$DIR" && sha256sum --check --quiet "SHA256SUMS-$STAMP")  # never ship a damaged dump
    echo "-> off-site: $STAMP"
    # Fixed paths inside the container, so every snapshot looks the same and only changes are uploaded.
    restic -v "$(cd "$DIR" && pwd)/$(basename "$DUMP")":/backup/postgres.dump:ro -v "$VOLUME":/backup/objects:ro \
      -- backup --host "$HOST" --tag nightly --tag "dump-$STAMP" /backup
    restic -- forget --host "$HOST" --tag nightly --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
    restic -- check
    "${DC[@]}" exec -T redis sh -c \
      'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli hset category:task-heartbeat backup.offsite "$(date +%s)"' \
      > /dev/null || echo "warning: could not record the off-site heartbeat" >&2
    echo "-> off-site copy done"
    ;;
  snapshots)
    private "$CONF"; private "$PASSWORD"
    start_rclone
    restic -- snapshots --host "$HOST"
    ;;
  check)
    private "$CONF"; private "$PASSWORD"
    start_rclone
    restic -- check --read-data-subset 5%
    ;;
  restore)
    private "$CONF"; private "$PASSWORD"
    start_rclone
    SNAP="${2:?usage: restore <snapshot|latest> <empty-dir>}"
    TARGET="${3:?usage: restore <snapshot|latest> <empty-dir>}"
    mkdir -p "$TARGET"
    [ -z "$(ls -A "$TARGET")" ] || { echo "not empty: $TARGET" >&2; exit 1; }
    restic -v "$(cd "$TARGET" && pwd)":/restore -- restore "$SNAP" --host "$HOST" --target /restore
    # The layout restore-test.sh and restore.sh expect. restic already verified every byte it restored.
    mv "$TARGET/backup/postgres.dump" "$TARGET/postgres-offsite.dump"
    (cd "$TARGET" && sha256sum postgres-offsite.dump > SHA256SUMS-offsite)
    echo "-> restored to $TARGET: postgres-offsite.dump, backup/objects/ (object store files)"
    echo "   test it: sudo ./deployment/scripts/restore-test.sh $TARGET"
    ;;
  rclone-config)
    # Interactive. Over SSH, first forward the port Google's sign-in returns to:
    #   ssh -L 53682:127.0.0.1:53682 <this machine>     then answer "y" to "Use web browser" and open the URL shown.
    install -d -m 700 -o root -g root "$RCLONE_DIR"
    docker run --rm -it --network host -v "$RCLONE_DIR":/config/rclone "$RCLONE_IMAGE" config
    [ -f "$RCLONE_DIR/rclone.conf" ] && chmod 600 "$RCLONE_DIR/rclone.conf"
    ;;
  copy-old)
    private "$CONF"; private "$PASSWORD"
    [ -n "$(remote)" ] || { echo "set RCLONE_REMOTE in $CONF first" >&2; exit 2; }
    OLD="$(sed -n 's/^RESTIC_REPOSITORY=//p' "$CONF" | tail -n 1)"
    [ -n "$OLD" ] || { echo "no RESTIC_REPOSITORY (the old target) in $CONF" >&2; exit 2; }
    start_rclone
    # Same password and chunker parameters as the old repository, so its data is reused as it is.
    if ! restic -- cat config > /dev/null 2>&1; then
      restic -- init --from-repo "$OLD" --from-password-file /run/restic-password --copy-chunker-params
    fi
    restic -- copy --from-repo "$OLD" --from-password-file /run/restic-password --host "$HOST"
    restic -- snapshots --host "$HOST"
    restic -- check
    echo "-> copied; the nightly backup now goes to $(remote) only"
    ;;
  *)
    echo "usage: $0 init|backup [dir]|snapshots|check|restore <snapshot> <dir>|rclone-config|copy-old" >&2; exit 2
    ;;
esac
