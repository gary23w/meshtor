#!/bin/bash
# Run as a normal Linux user. Never load the rules in the host namespace.
set -eu
cd "$(dirname "$0")/.."
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
unshare --user --map-root-user --net bash -eu <<'ISOLATED'
CURRENT_NET=$(readlink /proc/self/ns/net)
test -n "$CURRENT_NET"
test -n "$PARENT_NET"
test "$PARENT_NET" != "$CURRENT_NET"
ip link set lo up
ip link add sealedtest type dummy
ip addr add 192.0.2.1/24 dev sealedtest
ip -6 addr add 2001:db8::1/64 dev sealedtest nodad
ip link set sealedtest up
python3 -I -B - <<'PY'
import socket
import subprocess


def send(family, dest):
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        return sock.sendto(b"fixture", (dest, 1992))


cases = [(socket.AF_INET, "192.0.2.5", "127.0.0.1"),
         (socket.AF_INET6, "2001:db8::5", "::1")]
for family, dest, local in cases:
    assert send(family, dest) == 7
subprocess.run(["nft", "-f", "rootfs/etc/nftables-isolated.conf"], check=True)
for family, dest, local in cases:
    assert send(family, local) == 7
    try:
        send(family, dest)
    except PermissionError:
        print(family.name, "blocked on virtual interface, loopback allowed")
    else:
        raise AssertionError("unfiltered packet")
PY
ISOLATED
