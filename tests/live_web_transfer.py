"""Measure a disposable browser lease against the public fixture in surf_origin.py.
No addresses, payloads or credentials are logged. Linux write counts cover the
whole local gateway, including its own Tor housekeeping, during each download.
"""
from contextlib import ExitStack
from hashlib import sha256
from http.client import HTTPResponse
from pathlib import Path
import secrets
import socket
import struct
import sys
import tempfile
import time

from live_global_web import client
from destinations import onion_host
from surf_origin import BULK


def writes(pid):
    lines = (Path("/proc") / str(pid) / "io").read_text().splitlines()
    return int(next(line.split()[1] for line in lines if line.startswith("syscw:")))


def connect(port, host):
    s = socket.create_connection(("127.0.0.1", port), timeout=50)
    try:
        s.sendall(b"\x05\x01\x00")
        assert s.recv(2, socket.MSG_WAITALL) == b"\x05\x00"
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(host)]) + host.encode() + b"\x00P")
        assert s.recv(10, socket.MSG_WAITALL)[:2] == b"\x05\x00"
        return s
    except BaseException:
        s.close()
        raise


def trial(exe, host, work, cleanup):
    assert onion_host(host) and len(host) == 62
    hub = client(exe, work / "reader", cleanup, secrets.token_hex(18),
                 24000 + secrets.randbelow(16000))
    owner = cleanup.enter_context(socket.socket(socket.AF_UNIX))
    owner.settimeout(50)
    owner.connect(str(hub.control))
    pid, _, _ = struct.unpack("3i", owner.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    start = time.monotonic()
    owner.sendall(f"WEBX\n{hub.generation} strict {host} 80\n".encode())
    reply = cleanup.enter_context(owner.makefile("rb"))
    port = int(reply.readline(8))
    if reply.read(1) != b"R":
        raise AssertionError("Onion setup failed after %.3f seconds" % (time.monotonic() - start))
    print("Onion ready in %.3f seconds" % (time.monotonic()-start), flush=True)
    with connect(port, host) as stream:
        busy = False
        for i in range(3):
            before = writes(pid)
            start = time.monotonic()
            stream.sendall(f"GET /bulk HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
            with HTTPResponse(stream) as r:
                r.begin()
                assert r.status == 200 and r.length == len(BULK)
                received = bytearray(r.read(1))
                first = time.monotonic()
                while len(received) < len(BULK):
                    block = r.read(64 * 1024)
                    assert block
                    received.extend(block)
                    hub.tick()
                    if len(received) < len(BULK) and hub.public.web_busy:
                        busy = True
            end = time.monotonic()
            count = writes(pid)-before
            assert len(received) == len(BULK) and sha256(received).digest() == sha256(BULK).digest()
            print("verified", i+1, len(received), "first-ms", round((first-start)*1000),
                  "total-ms", round((end-start)*1000), "KiB/s", round(len(received)/1024/(end-start)),
                  "writes", count, flush=True)
        print("Reduced peer window during transfer", busy, flush=True)
        if "--baseline" not in sys.argv:
            assert busy
            deadline = time.monotonic() + 10
            while hub.public.web_busy and time.monotonic() < deadline:
                time.sleep(.1)
                hub.tick()
            assert not hub.public.web_busy
            print("Peer window recovered", flush=True)
        hub.record["web"] = False
        hub.routes()
        assert not hub.browser_gate()["web"] and reply.read(1) == b"" and stream.recv(1) == b""
        print("revoked", flush=True)


if __name__ == "__main__":
    if (len(sys.argv) not in (4, 5) or sys.argv[1] != "--live-tor" or not __debug__
            or len(sys.argv) == 5 and sys.argv[4] != "--baseline"):
        sys.exit("Use --live-tor /path/to/live /path/to/disposable/onion/hostname [--baseline]")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as temp, ExitStack() as cleanup:
        trial(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).read_text().strip(), Path(temp), cleanup)
