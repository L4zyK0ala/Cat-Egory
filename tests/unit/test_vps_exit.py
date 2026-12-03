"""deployment/vps-exit: what the VPS forwards, the home kill switch, and how compose wires egress-proxy into it.

The behaviour itself is tested end to end in network namespaces by deployment/vps-exit/selftest.sh (needs root:
`make wg-exit-selftest`); these tests keep the guarantees from being edited away.
"""
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
EXIT = ROOT / "deployment" / "vps-exit"


class ComposeLoader(yaml.SafeLoader):
    """Compose's `!reset` tag (drop a value from the base file) as a plain value."""


ComposeLoader.add_constructor("!reset", lambda loader, node: loader.construct_sequence(node)
                              if isinstance(node, yaml.SequenceNode) else None)


def rendered(*args: str) -> str:
    return subprocess.run(["bash", str(EXIT / "setup-vps.sh"), "--render-nft", "eth0", *args], check=True,
                          capture_output=True, text=True).stdout


def test_vps_forwards_only_web_traffic_to_public_addresses():
    nft = rendered()
    forward = nft[nft.index("chain forward"):nft.index("chain output")]
    accepts = [line.strip() for line in forward.splitlines() if line.strip().endswith("accept")]
    assert accepts == [
        "ct state established,related accept",
        'iifname "wg-exit" oifname "eth0" ip saddr 10.77.0.2 ip daddr != @blocked4 tcp dport { 80, 443 } '
        "ct state new accept",
    ]
    assert "policy drop" in forward
    blocked = nft[nft.index("set blocked4"):nft.index("chain input")]
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "127.0.0.0/8"):
        assert cidr in blocked, cidr  # private, CGNAT, link-local (cloud metadata), loopback
    assert 'oifname "eth0" ip saddr 10.77.0.2 masquerade' in nft


def test_vps_input_is_closed_except_ssh_wireguard_and_tunnel_dns():
    nft = rendered("--ssh-from", "203.0.113.7/32")
    chain = nft[nft.index("chain input"):nft.index("chain forward")]
    assert "policy drop" in chain
    assert "udp dport 51820 accept" in chain
    assert "ip saddr { 203.0.113.7/32 } tcp dport 22 ct state new limit rate" in chain
    assert re.search(r'iifname "wg-exit" ip saddr 10\.77\.0\.2 .* th dport 53 accept', chain)  # unbound: peer only


def test_setup_refuses_to_run_without_a_key_and_reads_the_psk_from_stdin():
    script = (EXIT / "setup-vps.sh").read_text()
    assert "PasswordAuthentication no" in script
    assert "no authorized_keys for root or any user" in script  # never locks itself out
    install = (EXIT / "install.sh").read_text()
    assert 'sudo cat "$DIR/psk" | "${SSH[@]}"' in install          # the preshared key travels on stdin only
    assert "--psk-stdin" in install and "$(cat" not in install.split("ARGS=")[1].split("\n")[0]


def test_home_kill_switch_is_up_before_the_tunnel():
    script = (EXIT / "wg-exit.sh").read_text()
    assert script.index("nft -f -") < script.index('ip link add "$WG" type wireguard')
    output = script[script.index("chain output"):script.index("chain input")]
    assert "policy drop" in output
    accepts = [line.strip() for line in output.splitlines() if line.strip().endswith("accept")]
    assert accepts == ["oif lo accept", "ct state established,related accept", 'oifname "$WG" accept',
                       'oifname "$UPLINK" ip daddr $VPS_IP udp dport $VPS_PORT accept']
    inbound = script[script.index("chain input"):script.index("\nEOF")]
    assert 'iifname != "$UPLINK" tcp dport 3128 accept' in inbound  # the proxy answers the crawl side only


def test_compose_moves_egress_proxy_into_the_tunnel():
    text = (ROOT / "deployment" / "docker-compose.vps-exit.yml").read_text()
    overlay = yaml.load(text, Loader=ComposeLoader)["services"]  # noqa: S506 (SafeLoader plus one tag)
    proxy, exit_ = overlay["egress-proxy"], overlay["wg-exit"]
    assert proxy["network_mode"] == "service:wg-exit"
    assert "networks: !reset []" in text  # its base-file networks go: it has no interfaces of its own
    assert exit_["networks"]["crawl"]["aliases"] == ["egress-proxy"]  # the crawler's proxy URL does not change
    assert exit_["cap_drop"] == ["ALL"] and exit_["cap_add"] == ["NET_ADMIN"]
    assert exit_["read_only"] is True and exit_["dns"] == ["10.77.0.1"]
    assert all(v.endswith(":ro") for v in exit_["volumes"]) and "docker.sock" not in str(exit_)
    makefile = (ROOT / "Makefile").read_text()
    assert "test -e /etc/cat-egory/wg-exit/wg-exit.env" in makefile
    assert "$(if $(VPSEXIT),-f deployment/docker-compose.vps-exit.yml)" in makefile
