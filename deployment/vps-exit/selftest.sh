#!/usr/bin/env bash
# End-to-end test of the crawler's VPS exit, on this machine, without the VPS and without Docker:
#   sudo bash deployment/vps-exit/selftest.sh        (or: make wg-exit-selftest)
#
# Builds five throw-away network namespaces (all named cgx-*, removed at the end):
#   cgx-crawl --- cgx-home (runs wg-exit.sh, as the container does) --- cgx-router --- cgx-vps (setup-vps.sh's ruleset)
#                                                                            `------ cgx-web (the "internet")
# The addresses are invented and exist only inside these namespaces; nothing reaches the real network.
# Checks: the web site sees the VPS address and never the home one; only tcp 80/443 to public addresses is forwarded;
# DNS and other UDP cannot leave; port 3128 answers the crawl side only; and with the tunnel gone and a route back
# to the home uplink, nothing gets out (the kill switch).
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
for tool in ip nft wg python3 curl; do command -v "$tool" > /dev/null || { echo "missing: $tool" >&2; exit 1; }; done

WORK="$(mktemp -d)"
# Ubuntu's AppArmor profile for /usr/bin/wg reads key files only under /etc/wireguard ("fopen: Permission denied"
# elsewhere), so the throw-away keys live there. The container's own wg (Alpine) is not under that profile.
install -d -m 700 /etc/wireguard
KEYS="$(mktemp -d /etc/wireguard/cgx-selftest.XXXXXX)"
PIDS=()
NS=(cgx-crawl cgx-home cgx-router cgx-vps cgx-web)
cleanup() {
  for pid in "${PIDS[@]}"; do kill "$pid" 2> /dev/null; done
  wait 2> /dev/null
  for ns in "${NS[@]}"; do ip netns del "$ns" 2> /dev/null; done
  rm -rf "$WORK" "$KEYS"
}
trap cleanup EXIT
for ns in "${NS[@]}"; do ip netns del "$ns" 2> /dev/null; ip netns add "$ns"; ip -n "$ns" link set lo up; done
nsx() { local ns="$1"; shift; ip netns exec "cgx-$ns" "$@"; }
link() {  # link <ns-a> <if-a> <addr-a> <ns-b> <if-b> <addr-b>
  ip link add "$2" netns "cgx-$1" type veth peer name "$5" netns "cgx-$4"
  ip -n "cgx-$1" addr add "$3" dev "$2"; ip -n "cgx-$1" link set "$2" up
  ip -n "cgx-$4" addr add "$6" dev "$5"; ip -n "cgx-$4" link set "$5" up
}

FAILED=0
check() {  # check <description> <command...>: passes when the command succeeds
  local what="$1"; shift
  if "$@" > /dev/null 2>&1; then echo "  ok    $what"; else echo "  FAIL  $what"; FAILED=1; fi
}
refuse() {  # refuse <description> <command...>: passes when the command fails
  local what="$1"; shift
  if "$@" > /dev/null 2>&1; then echo "  FAIL  $what"; FAILED=1; else echo "  ok    $what"; fi
}

echo "-> namespaces"
link home h0 11.0.0.2/24 router r0 11.0.0.1/24
link vps v0 12.0.0.2/24 router r1 12.0.0.1/24
link web w0 13.0.0.2/24 router r2 13.0.0.1/24
link crawl c0 172.31.0.2/24 home c1 172.31.0.1/24
ip -n cgx-web addr add 192.168.77.1/24 dev w0            # a "private" address beyond the VPS
ip -n cgx-home route add default via 11.0.0.1
ip -n cgx-vps route add default via 12.0.0.1
ip -n cgx-web route add default via 13.0.0.1
ip -n cgx-router route add 192.168.77.0/24 via 13.0.0.2
nsx router sysctl -qw net.ipv4.ip_forward=1
nsx vps sysctl -qw net.ipv4.ip_forward=1

echo "-> services on the web side"
nsx web python3 -m http.server 80 --bind 0.0.0.0 --directory "$WORK" > /dev/null 2> "$WORK/web80.log" & PIDS+=($!)
nsx web python3 -m http.server 8080 --bind 0.0.0.0 --directory "$WORK" > /dev/null 2> "$WORK/web8080.log" & PIDS+=($!)
nsx web python3 -c '
import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("0.0.0.0", 53))
while True:
    data, addr = s.recvfrom(512); print(addr[0], data.decode(errors="replace"), flush=True)
' > "$WORK/udp53.log" & PIDS+=($!)
nsx home python3 -m http.server 3128 --bind 0.0.0.0 --directory "$WORK" > /dev/null 2>&1 & PIDS+=($!)   # the proxy

echo "-> VPS: WireGuard + setup-vps.sh's nftables ruleset"
umask 077
wg genkey > "$KEYS/vps.key"; wg genkey > "$KEYS/home.key"; wg genpsk > "$KEYS/psk"
umask 022
VPS_PUB="$(wg pubkey < "$KEYS/vps.key")"; HOME_PUB="$(wg pubkey < "$KEYS/home.key")"
nsx vps ip link add wg-exit type wireguard
if ! nsx vps wg set wg-exit private-key "$KEYS/vps.key" listen-port 51820 \
  peer "$HOME_PUB" preshared-key "$KEYS/psk" allowed-ips 10.77.0.2/32; then
  echo "  FAIL  wg cannot read the test keys in $KEYS"; exit 1
fi
nsx vps ip addr add 10.77.0.1/30 dev wg-exit
nsx vps ip link set wg-exit up
bash "$HERE/setup-vps.sh" --render-nft v0 > "$WORK/vps.nft"
if ! nsx vps nft -f "$WORK/vps.nft"; then echo "  FAIL  the VPS ruleset does not load"; exit 1; fi
echo "  ok    the VPS ruleset loads"

echo "-> home: wg-exit.sh (the container's entry point)"
nsx home env WG_EXIT_ENDPOINT=12.0.0.2:51820 WG_EXIT_PEER_PUBLIC_KEY="$VPS_PUB" \
  WG_EXIT_KEY_FILE="$KEYS/home.key" WG_EXIT_PSK_FILE="$KEYS/psk" WG_EXIT_OK_FILE="$WORK/ok" \
  sh "$HERE/wg-exit.sh" > "$WORK/wg-exit.log" 2>&1 & PIDS+=($!)
for _ in $(seq 1 15); do
  sleep 1
  nsx home curl -s -o /dev/null --max-time 2 http://13.0.0.2/warmup && break
  kill -0 "${PIDS[-1]}" 2> /dev/null || { echo "  FAIL  wg-exit.sh stopped:"; sed 's/^/    /' "$WORK/wg-exit.log"; exit 1; }
done

echo "-> checks"
fetch() { nsx "$1" curl -s -o /dev/null --max-time 3 "$2"; }
check "a handshake with the VPS" sh -c "ip netns exec cgx-home wg show wg0 latest-handshakes | awk '{exit !(\$2 > 0)}'"
check "http through the tunnel reaches the web site" fetch home http://13.0.0.2/through-tunnel
check "the web site sees the VPS address (12.0.0.2)" grep -q '^12\.0\.0\.2 .*through-tunnel' "$WORK/web80.log"
refuse "the web site never sees the home address (11.0.0.2)" grep -q '^11\.0\.0\.2 ' "$WORK/web80.log"
refuse "ports other than 80/443 are not forwarded (8080)" fetch home http://13.0.0.2:8080/other-port
refuse "private addresses beyond the VPS are not reached" fetch home http://192.168.77.1/private
refuse "...and the request did not arrive there" grep -q 'private' "$WORK/web80.log"
nsx home python3 -c 'import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"dns-through-tunnel", ("13.0.0.2", 53))'
check "the crawl side reaches the proxy port 3128" fetch crawl http://172.31.0.1:3128/
refuse "the uplink side cannot reach port 3128" fetch router http://11.0.0.2:3128/

echo "-> kill switch: tunnel gone, a route back to the home uplink"
nsx home ip link del wg0
nsx home ip route replace default via 11.0.0.1 dev h0
refuse "http does not leave without the tunnel" fetch home http://13.0.0.2/after-tunnel-gone
refuse "...and never arrived from the home address" grep -q 'after-tunnel-gone' "$WORK/web80.log"
nsx home python3 -c 'import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"dns-without-tunnel", ("13.0.0.2", 53))' 2> /dev/null
sleep 1
refuse "UDP (DNS) never reached the internet, with or without the tunnel" test -s "$WORK/udp53.log"
check "the home kill switch counted the blocked packets" sh -c \
  "ip netns exec cgx-home nft list chain inet wg_exit output | grep -Eq 'counter packets [1-9]'"
check "the VPS counted the refused tunnel traffic" sh -c \
  "ip netns exec cgx-vps nft list chain inet filter forward | grep -Eq 'counter packets [1-9]'"

echo
if [ "$FAILED" = 0 ]; then echo "selftest: all checks passed"; else echo "selftest: FAILED"; sed 's/^/  wg-exit.sh: /' "$WORK/wg-exit.log"; fi
exit "$FAILED"
