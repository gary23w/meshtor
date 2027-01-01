"""Opt-in transfer measurements on two temporary private peers. No public posts."""
from contextlib import ExitStack
import heapq
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

from live_social import Window, report, wait_for
from tfc_pair import Shelf, start, stop, port
from shelf import CHUNK, SPAN


def mode(path, request=b"MODE\n"):
    with socket.socket(socket.AF_UNIX) as control:
        control.settimeout(3)
        control.connect(str(path))
        control.sendall(request)
        with control.makefile("rb") as reply:
            return tuple(map(int, reply.readline(64).split()))


def trial(exe, network, home, stack, disconnect=None):
    base = 23000 + secrets.randbelow(16000)
    lab = secrets.token_hex(16)
    lan = port()
    children = []

    def node(name, offset):
        path = home / name
        if not network:
            return start(stack, path, exe, lan)
        path.mkdir(mode=0o700)
        env = dict(HOME=str(path), PATH=os.defpath, TMPDIR=str(path), MT_OFFSET=str(base + offset),
                   MT_LAB=lab, MT_PRIVATE_ONLY="1", XDG_STATE_HOME=str(path / "state"),
                   XDG_CACHE_HOME=str(path / "cache"), XDG_DATA_HOME=str(path / "data"))
        child = subprocess.Popen([exe], env=env, cwd=path, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stack.callback(stop, child)
        children.append(child)
        return path / "control"

    def room(path, op):
        wait_for(path.is_socket, 195, "service startup")
        assert mode(path) == (0, 0, 0, 0, 0)
        w = Window(path, "ROOM\n" + op)
        stack.callback(w.close)
        return w

    a, b = node("a", 0), node("b", 4)
    token = secrets.token_hex(16)
    host = room(a, "NEW" if network else "LOCAL " + token)
    guest = room(b, "JOIN " + host.invite if network else "PEER " + token + " 127.0.0.1")
    wait_for(lambda: host.peers.get(guest.me) == guest.peers.get(host.me) == "1",
             220 if network else 15, "private connection")
    report("Two private peers ready over " + ("live Tor" if network else "loopback"))
    events = []
    callbacks = []

    def schedule(delay, callback):
        heapq.heappush(callbacks, (time.monotonic() + delay / 1000, callback))

    def deliver(sender):
        def send(peer, event):
            sent, eligible = sender.post(peer, json.dumps(event, separators=(",", ":")))
            assert eligible in (0, 1)
            return (sent, eligible) == (1, 1)
        return send

    publisher = Shelf(deliver(host), events.append, schedule)
    reader = Shelf(deliver(guest), events.append, schedule)

    def transfer(label, source, drop=None, interrupt=False):
        key = host.me, publisher.publish(source, guest.me)
        output = home / (label + "-received")
        started = None
        dropped = False
        broken = False
        paused = False
        restored = False
        before = [set(host.peers), set(guest.peers)]
        deadline = time.monotonic() + 165
        while time.monotonic() < deadline:
            for i, (window, other, shelf) in enumerate(((host, guest, publisher), (guest, host, reader))):
                online = set(window.peers)
                if online != before[i]:
                    shelf.sync(online - before[i], online)
                    before[i] = online
                    if i and broken and not online and reader.pending:
                        paused = reader.pending["paused"]
                        report("Receiver detected disconnect with partial bytes retained")
                    if i and paused and online == {host.me}:
                        restored = True
                        report("Original peer automatically reconnected")
                while not window.msgs.empty():
                    peer, direct, raw = window.msgs.get_nowait()
                    assert peer == other.me and direct == "1"
                    event = json.loads(raw)
                    if event["t"] == "data" and event["offset"] == drop and not dropped:
                        dropped = True
                        continue
                    shelf.receive(peer, event)
            if started is None and key in reader.offers:
                started = time.monotonic()
                reader.request(key, output)
            while callbacks and callbacks[0][0] <= time.monotonic():
                heapq.heappop(callbacks)[1]()
            reader.expire()
            if interrupt and not broken and reader.pending and reader.pending["received"] >= SPAN:
                assert reader.pending["received"] < source.stat().st_size
                assert network and len(children) == 2 and children[1].poll() is None
                disconnect(children[1])
                broken = True
                report("Interrupted the receiving test peer's Tor connection")
            if started is not None and reader.pending is None:
                elapsed = time.monotonic() - started
                assert output.is_file() and output.read_bytes() == source.read_bytes(), events[-1:]
                assert drop is None or dropped
                assert not interrupt or (broken and paused and restored)
                report(f"{label} verified {output.stat().st_size} bytes in {elapsed:.3f} s "
                       f"({output.stat().st_size / 1024 / elapsed:.1f} KiB/s)")
                return
            time.sleep(.003)
        raise AssertionError("file transfer stalled")

    def chat(label):
        for left, right in ((host, guest), (guest, host)):
            nonce = secrets.token_hex(8)
            assert left.post("*", nonce) == (1, 1)
            assert right.msgs.get(timeout=25) == (left.me, "0", nonce)
        report(label + " chat passed in both directions")

    small, large = home / "small", home / "large"
    small.write_bytes(os.urandom(SPAN))
    large.write_bytes(os.urandom(1024 * 1024))
    chat("Standard")
    transfer("Standard", small)
    transfer("Standard-large", large)
    if disconnect is not None:
        transfer("Standard-disconnect", large, interrupt=True)
        chat("Reconnected")
    assert mode(a, b"TFC1\n")[0] == 1
    wait_for(lambda: mode(b)[3:] == (1, 1), 20, "outgoing cover not observed")
    assert mode(b)[0] == 0
    chat("Mixed")
    assert mode(b, b"TFC1\n")[0] == 1
    wait_for(lambda: mode(a)[3:] == (1, 1), 20, "incoming cover not observed")
    chat("TFC")
    transfer("TFC-steady", small)
    for path in (a, b):
        assert mode(path, b"TFC0\n")[0] == 0
    chat("Standard restored")
    transfer("Standard-restored", small)
    transfer("Standard-missing-block", large, CHUNK)
    assert mode(a)[0] == mode(b)[0] == 0
    chat("After retry")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("--offline", "--live-tor") or not __debug__:
        raise SystemExit("Run tests/peer_modes.py --offline|--live-tor out/bin/live")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder, ExitStack() as stack:
        trial(Path(sys.argv[2]).resolve(strict=True), sys.argv[1] == "--live-tor", Path(folder), stack)
    report("PASS. Temporary peers closed.")
