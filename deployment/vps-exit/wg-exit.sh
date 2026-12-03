#!/bin/sh
# Entry point of the `wg-exit` container (deployment/docker-compose.vps-exit.yml). egress-proxy shares this
# container's network namespace, so everything the crawler fetches leaves through the WireGuard tunnel to the VPS
# (deployment/vps-exit/setup-vps.sh) and the sites see the VPS address, never the home one.
#
# Order matters: the kill switch is in place before the tunnel exists. Output is dropped except
#   * loopback (Docker's embedded DNS at 127.0.0.11 lives there; it forwards to unbound on the VPS through wg0),
#   * replies on connections already established (the crawler talking to the proxy on :3128),
#   * the tunnel itself (wg0), and
#   * UDP to the VPS endpoint, out of the interface that has the Docker gateway.
# If the tunnel is down, nothing can get out at all: crawling fails, it never falls back to the home address.
#
# Settings (environment): WG_EXIT_ENDPOINT=<vps ipv4>:<port>, WG_EXIT_PEER_PUBLIC_KEY=<VPS public key>,
# WG_EXIT_ADDRESS (10.77.0.2/30), WG_EXIT_MTU (1380). Secrets, read-only files: /run/wg-exit/home.key,
# /run/wg-exit/psk. The healthcheck reads /tmp/wg-exit.ok: refreshed while the last handshake is under 3 minutes old.
set -eu

ENDPOINT="${WG_EXIT_ENDPOINT:?set WG_EXIT_ENDPOINT}"
PEER="${WG_EXIT_PEER_PUBLIC_KEY:?set WG_EXIT_PEER_PUBLIC_KEY}"
ADDRESS="${WG_EXIT_ADDRESS:-10.77.0.2/30}"
MTU="${WG_EXIT_MTU:-1380}"
KEY="${WG_EXIT_KEY_FILE:-/run/wg-exit/home.key}"
PSK="${WG_EXIT_PSK_FILE:-/run/wg-exit/psk}"
OK="${WG_EXIT_OK_FILE:-/tmp/wg-exit.ok}"
WG="${WG_EXIT_IFACE:-wg0}"   # the variables above other than WG_EXIT_ENDPOINT/PEER are for selftest.sh

VPS_IP="${ENDPOINT%:*}"
VPS_PORT="${ENDPOINT##*:}"
case "$VPS_IP" in *[!0-9.]*|"") echo "wg-exit: WG_EXIT_ENDPOINT must be <ipv4>:<port>" >&2; exit 1 ;; esac
case "$VPS_PORT" in *[!0-9]*|"") echo "wg-exit: WG_EXIT_ENDPOINT must be <ipv4>:<port>" >&2; exit 1 ;; esac
[ -s "$KEY" ] && [ -s "$PSK" ] || { echo "wg-exit: $KEY and $PSK must be mounted" >&2; exit 1; }

# The interface Docker gave a default route: the `egress` network. Only it may carry the tunnel's UDP.
UPLINK="$(ip -4 route show default | awk '{print $5; exit}')"
GATEWAY="$(ip -4 route show default | awk '{print $3; exit}')"
[ -n "$UPLINK" ] && [ -n "$GATEWAY" ] || { echo "wg-exit: no default route (is the egress network attached?)" >&2; exit 1; }

echo "wg-exit: kill switch (only udp to $VPS_IP:$VPS_PORT via $UPLINK)"
nft -f - <<EOF
table inet wg_exit
delete table inet wg_exit
table inet wg_exit {
  chain output {
    type filter hook output priority filter; policy drop;
    oif lo accept
    ct state established,related accept
    oifname "$WG" accept
    oifname "$UPLINK" ip daddr $VPS_IP udp dport $VPS_PORT accept
    counter comment "blocked: would have left without the tunnel"
  }
  chain input {
    type filter hook input priority filter; policy drop;
    iif lo accept
    ct state established,related accept
    iifname "$UPLINK" ip saddr $VPS_IP udp sport $VPS_PORT accept
    iifname != "$UPLINK" tcp dport 3128 accept
  }
}
EOF

echo "wg-exit: tunnel to $ENDPOINT"
ip link del "$WG" 2> /dev/null || true
ip link add "$WG" type wireguard
wg set "$WG" private-key "$KEY" peer "$PEER" preshared-key "$PSK" endpoint "$ENDPOINT" \
  allowed-ips 0.0.0.0/0 persistent-keepalive 25
ip addr add "$ADDRESS" dev "$WG"
ip link set "$WG" mtu "$MTU" up
ip route replace "$VPS_IP/32" via "$GATEWAY" dev "$UPLINK"
ip route replace default dev "$WG"

trap 'rm -f "$OK"; ip link del "$WG" 2> /dev/null; exit 0' TERM INT
while :; do
  last="$(wg show "$WG" latest-handshakes | awk '{print $2; exit}')"
  now="$(date +%s)"
  if [ -n "$last" ] && [ "$last" -gt 0 ] && [ $((now - last)) -lt 180 ]; then
    touch "$OK"
  else
    rm -f "$OK"
  fi
  sleep 10 &
  wait $!
done
