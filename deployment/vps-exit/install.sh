#!/usr/bin/env bash
# Connects the home stack to the crawler's exit VPS. Run as your own user (it asks for sudo where needed):
#   make wg-exit-vps VPS=<vps ipv4> [VPS_USER=root] [VPS_PORT=51820] [SSH_FROM=<cidr,...>]
#
# 1. Makes the home WireGuard key and the preshared key in /etc/cat-egory/wg-exit/ (root, 0600) unless present.
# 2. Copies setup-vps.sh to the VPS and runs it there (as root, or with sudo), with the preshared key on standard
#    input: it never appears on a command line, in a log or on screen.
# 3. Writes /etc/cat-egory/wg-exit/wg-exit.env (endpoint and the VPS public key; not secret). From then on `make up`
#    adds docker-compose.vps-exit.yml and the crawler's traffic leaves through the VPS.
# SSH uses ~/.ssh/vps_exit_ed25519 (SSH_KEY= to change). The VPS host key is accepted on first contact.
set -euo pipefail

VPS="${VPS:?VPS=<vps ipv4 address>}"
VPS_USER="${VPS_USER:-root}"
VPS_PORT="${VPS_PORT:-51820}"
SSH_FROM="${SSH_FROM:-}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/vps_exit_ed25519}"
DIR=/etc/cat-egory/wg-exit
HERE="$(cd "$(dirname "$0")" && pwd)"

[[ "$VPS" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || { echo "VPS must be an IPv4 address" >&2; exit 2; }
[[ "$VPS_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || { echo "VPS_USER is not a user name" >&2; exit 2; }
[[ "$VPS_PORT" =~ ^[0-9]+$ ]] || { echo "VPS_PORT must be a number" >&2; exit 2; }
[[ -z "$SSH_FROM" || "$SSH_FROM" =~ ^[0-9./,]+$ ]] || { echo "SSH_FROM takes IPv4 CIDRs, comma separated" >&2; exit 2; }
[ -r "$SSH_KEY" ] || { echo "no SSH key at $SSH_KEY" >&2; exit 1; }
SSH=(ssh -i "$SSH_KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new "$VPS_USER@$VPS")

echo "-> keys in $DIR"
sudo install -d -m 755 "$DIR"
sudo sh -c "umask 077; cd '$DIR'; [ -s home.key ] || wg genkey > home.key; [ -s psk ] || wg genpsk > psk"
HOME_PUB="$(sudo cat "$DIR/home.key" | wg pubkey)"

echo "-> setting up the VPS ($VPS_USER@$VPS)"
"${SSH[@]}" "cat > /tmp/cat-egory-setup-vps.sh" < "$HERE/setup-vps.sh"
ARGS="--peer-public-key $HOME_PUB --psk-stdin --port $VPS_PORT"
[ -n "$SSH_FROM" ] && ARGS="$ARGS --ssh-from $SSH_FROM"
OUT="$(sudo cat "$DIR/psk" | "${SSH[@]}" \
  "if [ \"\$(id -u)\" = 0 ]; then bash /tmp/cat-egory-setup-vps.sh $ARGS; else sudo bash /tmp/cat-egory-setup-vps.sh $ARGS; fi; rc=\$?; rm -f /tmp/cat-egory-setup-vps.sh; exit \$rc")"
echo "$OUT" | grep -v '^VPS_PUBLIC_KEY='
VPS_PUB="$(echo "$OUT" | sed -n 's/^VPS_PUBLIC_KEY=//p' | tail -n 1)"
[[ "$VPS_PUB" =~ ^[A-Za-z0-9+/]{43}=$ ]] || { echo "the VPS did not report its public key" >&2; exit 1; }

echo "-> $DIR/wg-exit.env"
printf 'WG_EXIT_ENDPOINT=%s:%s\nWG_EXIT_PEER_PUBLIC_KEY=%s\n' "$VPS" "$VPS_PORT" "$VPS_PUB" \
  | sudo tee "$DIR/wg-exit.env" > /dev/null
sudo chmod 644 "$DIR/wg-exit.env"
echo "done. Next: sudo make up   (then check: make wg-exit-check)"
