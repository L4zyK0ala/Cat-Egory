#!/usr/bin/env bash
# Turns a fresh Ubuntu 24.04 VPS into the crawler's exit: the home egress-proxy's web traffic leaves from here, so
# the sites the crawler opens (phishing, malware) see this address and never the home one.
#
# The VPS holds no data and no application secret. It runs only:
#   * WireGuard (interface wg-exit, 10.77.0.1/30; the home side is 10.77.0.2), with a preshared key on top of the
#     Curve25519 handshake;
#   * nftables: forwards only NEW tcp 80/443 from the tunnel to public addresses (never private, CGNAT, link-local or
#     the provider's metadata range), masquerades it, and drops everything else; input allows SSH (rate limited,
#     optionally only from --ssh-from), the WireGuard port, ICMP, and DNS from the tunnel peer;
#   * unbound: a validating recursive resolver for the tunnel peer only, so the names the crawler looks up do not
#     leave from home either;
#   * key-only SSH and unattended security upgrades (reboots at 04:30 when an update needs it; the tunnel comes back
#     by itself).
#
# Run as root on the VPS. deployment/vps-exit/install.sh copies this file over SSH and passes the preshared key on
# standard input (never as an argument, never printed). By hand:
#   cat psk | sudo bash setup-vps.sh --peer-public-key <home public key> --psk-stdin [--port 51820] [--ssh-from CIDR,...]
# Safe to run again: keys are kept, configuration is rewritten. The last line printed is VPS_PUBLIC_KEY=<key>.
# `--render-nft <wan interface>` only prints the nftables ruleset and changes nothing (deployment/vps-exit/selftest.sh
# applies exactly this ruleset in a network namespace).
set -euo pipefail

PORT=51820
PEER_PUB=""
PSK_STDIN=0
SSH_FROM=""
RENDER_WAN=""
VPS_ADDR=10.77.0.1
PEER_ADDR=10.77.0.2
IFACE=wg-exit

while [ $# -gt 0 ]; do
  case "$1" in
    --peer-public-key) PEER_PUB="${2:-}"; shift 2 ;;
    --psk-stdin) PSK_STDIN=1; shift ;;
    --port) PORT="${2:-}"; shift 2 ;;
    --ssh-from) SSH_FROM="${2:-}"; shift 2 ;;
    --render-nft) RENDER_WAN="${2:-}"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

die() { echo "setup-vps: $*" >&2; exit 1; }
[[ "$PORT" =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || die "--port takes 1024-65535"
SSH_MATCH=""
if [ -n "$SSH_FROM" ]; then
  [[ "$SSH_FROM" =~ ^[0-9./,]+$ ]] || die "--ssh-from takes IPv4 addresses or CIDRs, comma separated"
  SSH_MATCH="ip saddr { ${SSH_FROM//,/, } } "
fi

render_nft() {  # $1: the WAN interface
  cat <<NFT
#!/usr/sbin/nft -f
# Written by Cat-Egory's setup-vps.sh; rerun it instead of editing.
flush ruleset

table inet filter {
  # Never forwarded to: private, shared (CGNAT), loopback, link-local (incl. cloud metadata), documentation,
  # benchmarking, multicast and reserved ranges.
  set blocked4 {
    type ipv4_addr
    flags interval
    elements = { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24,
                 192.0.2.0/24, 192.168.0.0/16, 198.18.0.0/15, 198.51.100.0/24, 203.0.113.0/24, 224.0.0.0/3 }
  }

  chain input {
    type filter hook input priority filter; policy drop;
    ct state established,related accept
    ct state invalid drop
    iif lo accept
    ip protocol icmp limit rate 20/second accept
    meta l4proto ipv6-icmp accept
    udp dport $PORT accept
    ${SSH_MATCH}tcp dport 22 ct state new limit rate 10/minute burst 10 packets accept
    iifname "$IFACE" ip saddr $PEER_ADDR meta l4proto { tcp, udp } th dport 53 accept
  }

  chain forward {
    type filter hook forward priority filter; policy drop;
    ct state established,related accept
    iifname "$IFACE" oifname "$1" ip saddr $PEER_ADDR ip daddr != @blocked4 tcp dport { 80, 443 } ct state new accept
    iifname "$IFACE" counter drop comment "refused tunnel traffic"
  }

  chain output {
    type filter hook output priority filter; policy accept;
  }
}

table ip nat {
  chain postrouting {
    type nat hook postrouting priority srcnat; policy accept;
    oifname "$1" ip saddr $PEER_ADDR masquerade
  }
}
NFT
}

if [ -n "$RENDER_WAN" ]; then
  render_nft "$RENDER_WAN"
  exit 0
fi

[ "$(id -u)" = 0 ] || die "run as root"
[[ "$PEER_PUB" =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$ ]] || die "--peer-public-key needs the home side's WireGuard public key"
PSK=""
if [ "$PSK_STDIN" = 1 ]; then
  IFS= read -r PSK || true
  [[ "$PSK" =~ ^[A-Za-z0-9+/]{43}=$ ]] || die "the preshared key on standard input is not a WireGuard key"
fi

# Never lock ourselves out: password logins are switched off below, so a key must already be in place.
if ! compgen -G "/root/.ssh/authorized_keys" > /dev/null && ! compgen -G "/home/*/.ssh/authorized_keys" > /dev/null; then
  die "no authorized_keys for root or any user: add your SSH public key first"
fi

export DEBIAN_FRONTEND=noninteractive
echo "-> packages"
apt-get update -qq
apt-get install -y -qq wireguard-tools nftables unbound unattended-upgrades > /dev/null

# WireGuard needs the kernel module: a container-type VPS (OpenVZ, LXC) cannot load it.
if ! ip link add wg-probe type wireguard 2> /dev/null; then
  die "this VPS cannot create WireGuard interfaces (container virtualisation?); ask the provider for KVM"
fi
ip link del wg-probe

WAN="$(ip -4 route show default | awk '{print $5; exit}')"
[ -n "$WAN" ] || die "no IPv4 default route"

echo "-> WireGuard ($IFACE on udp/$PORT)"
install -d -m 700 /etc/wireguard
umask 077
[ -s /etc/wireguard/exit.key ] || wg genkey > /etc/wireguard/exit.key
{
  echo "[Interface]"
  echo "Address = $VPS_ADDR/30"
  echo "ListenPort = $PORT"
  echo "PrivateKey = $(cat /etc/wireguard/exit.key)"
  echo
  echo "[Peer]"
  echo "PublicKey = $PEER_PUB"
  if [ -n "$PSK" ]; then echo "PresharedKey = $PSK"; fi
  echo "AllowedIPs = $PEER_ADDR/32"
} > "/etc/wireguard/$IFACE.conf"
umask 022

cat > /etc/sysctl.d/90-cat-egory-exit.conf <<SYSCTL
net.ipv4.ip_forward = 1
net.ipv4.conf.all.rp_filter = 1
SYSCTL
sysctl -q --system

echo "-> nftables"
# Provider images that ship UFW enabled would reload their own rules over these at boot: one firewall only.
if command -v ufw > /dev/null && systemctl is-enabled -q ufw 2> /dev/null; then
  ufw --force disable > /dev/null
  systemctl disable -q --now ufw
fi
render_nft "$WAN" > /etc/nftables.conf
nft -c -f /etc/nftables.conf
systemctl enable -q nftables
systemctl restart nftables

echo "-> unbound (resolver for the tunnel peer only)"
cat > /etc/unbound/unbound.conf.d/cat-egory-exit.conf <<UNBOUND
server:
  interface: 127.0.0.1
  interface: $VPS_ADDR
  ip-freebind: yes          # starts before the WireGuard interface exists
  access-control: 127.0.0.0/8 allow
  access-control: $PEER_ADDR/32 allow
  hide-identity: yes
  hide-version: yes
  qname-minimisation: yes
  prefetch: yes
UNBOUND
unbound-checkconf > /dev/null
systemctl enable -q unbound

systemctl enable -q "wg-quick@$IFACE"
systemctl restart "wg-quick@$IFACE"
systemctl restart unbound

echo "-> SSH: keys only"
cat > /etc/ssh/sshd_config.d/10-cat-egory.conf <<'SSHD'
# Read before the cloud image's 50-cloud-init.conf, so these win.
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding no
SSHD
sshd -t
# Ubuntu 24.04 starts sshd from ssh.socket; either way the next connection reads the new settings.
systemctl try-reload-or-restart ssh.service 2> /dev/null || systemctl try-reload-or-restart sshd.service 2> /dev/null || true

echo "-> unattended security upgrades"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'APT'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT
cat > /etc/apt/apt.conf.d/52cat-egory-reboot <<'APT'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
APT

echo "done: $IFACE up on udp/$PORT, forwarding tcp 80/443 for $PEER_ADDR via $WAN"
echo "VPS_PUBLIC_KEY=$(wg pubkey < /etc/wireguard/exit.key)"
