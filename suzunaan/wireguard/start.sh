#!/bin/sh
set -eu
test "$(cat /proc/sys/net/ipv4/ip_forward)" = 1
# A container restart can reuse the Pod network namespace.
if ip link show wg0 >/dev/null 2>&1; then
    ip link del wg0
fi
if nft list table inet vpn >/dev/null 2>&1; then
    nft delete table inet vpn
fi
version=$(readlink /keys/..data)
lan=$(cat /keys/lan)
case "$lan" in
    ""|*[!0-9.,/\ ]*) exit 1 ;;
esac
nft -f - 2>/dev/null <<EOF
table inet vpn {
    set lan {
        type ipv4_addr
        flags interval
        elements = { $lan }
    }
    chain input {
        type filter hook input priority filter; policy accept;
        iifname "wg0" drop
    }
    chain forward {
        type filter hook forward priority filter; policy drop;
        iifname "wg0" oifname "eth0" ip saddr 10.253.0.0/24 ip daddr @lan accept
        iifname "eth0" oifname "wg0" ct state established,related accept
    }
    chain postrouting {
        type nat hook postrouting priority srcnat; policy accept;
        oifname "eth0" ip saddr 10.253.0.0/24 ip daddr @lan masquerade
    }
}
EOF
ip link add wg0 type wireguard
wg setconf wg0 /keys/peers.conf 2>/dev/null
wg set wg0 private-key /keys/privateKey listen-port 51820
case "$(wg show wg0 public-key)" in
    ""|"(none)") exit 1 ;;
esac
ip addr add 10.253.0.1/24 dev wg0
ip link set wg0 mtu 1380 up
# Restart on an atomic Secret volume update, including peer revocations.
while [ "$(readlink /keys/..data)" = "$version" ]; do
    sleep 10
done
ip link del wg0
