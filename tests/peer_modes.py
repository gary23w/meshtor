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


def trial(exe, network, home, stack, disconnect=None, compare=False,
          paired_large=False, compare_lead=False, delay_requests=False):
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
        # Use the same opt-in, per-window recovery identity as private Chat.
        keep = f"KEEP {secrets.token_hex(32)}\n" if network else ""
        w = Window(path, "ROOM\n" + keep + op)
        stack.callback(w.close)
        return w

    a, b = node("a", 0), node("b", 4)
    token = secrets.token_hex(16)
    host = room(a, "NEW" if network else "LOCAL " + token)
    guest = room(b, "JOIN " + host.invite if network else "PEER " + token + " 127.0.0.1")
    wait_for(lambda: host.peers.get(guest.me) == guest.peers.get(host.me) == "1",
             220 if network else 15, "private connection")
    report("Two private peers ready over " + ("live Tor" if network else "loopback"))
    if delay_requests:
        assert compare_lead and not network
        report("Controlled delay of 600 ms before handling each file request")
    events = []
    callbacks = []

    def schedule(delay, callback):
        heapq.heappush(callbacks, (time.monotonic() + delay / 1000, callback))

    advertise = True

    def deliver(sender):
        def send(peer, event):
            if event["t"] == "offer" and not advertise:
                omit = {"lead"} if compare_lead else {"flow", "lead"}
                event = {k: v for k, v in event.items() if k not in omit}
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
        negotiated = False
        marker = secrets.token_hex(10)
        sent_at = None
        delivered = {}
        dropped = False
        broken = False
        paused = False
        restored = False
        before = [set(host.peers), set(guest.peers)]
        chat_in_flight = label == "Standard-sustained" or compare_lead
        peak = 0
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
                    if sent_at is not None and (peer, direct, raw) == (other.me, "0", marker):
                        delivered[i] = time.monotonic() - sent_at
                        continue
                    assert peer == other.me and direct == "1"
                    event = json.loads(raw)
                    if event["t"] == "get" and event.get("flow"):
                        negotiated = True
                    if event["t"] == "data" and event["offset"] == drop and not dropped:
                        dropped = True
                        continue
                    if delay_requests and event["t"] == "get":
                        # Delay only the fixture's handling of this authenticated
                        # request. Chat and the actual transport continue running.
                        schedule(600, lambda e=event, p=peer: publisher.receive(p, e))
                    else:
                        shelf.receive(peer, event)
            if started is None and key in reader.offers:
                started = time.monotonic()
                reader.request(key, output)
            while callbacks and callbacks[0][0] <= time.monotonic():
                heapq.heappop(callbacks)[1]()
            reader.expire()
            if reader.pending:
                pending = reader.pending
                outstanding = pending["asked"] - pending["received"]
                peak = max(peak, (outstanding + SPAN - 1) // SPAN)
            if (chat_in_flight and sent_at is None and reader.pending
                    and reader.pending["received"] >= 1024 * 1024):
                sent_at = time.monotonic()
                assert host.post("*", marker) == guest.post("*", marker) == (1, 1)
            if interrupt and not broken and reader.pending and reader.pending["received"] >= SPAN:
                assert reader.pending["received"] < source.stat().st_size
                assert network and len(children) == 2 and children[1].poll() is None
                disconnect(children[1])
                broken = True
                report("Interrupted the receiving test peer's Tor connection")
            if started is not None and reader.pending is None:
                elapsed = time.monotonic() - started
                assert output.is_file() and output.read_bytes() == source.read_bytes(), events[-1:]
                if compare and source.stat().st_size > SPAN:
                    assert negotiated == (advertise or compare_lead)
                    if compare_lead:
                        assert 1 <= peak <= (8 if advertise else 4)
                        if delay_requests and advertise:
                            assert peak > 4
                        report(f"Maximum outstanding windows {peak}")
                if chat_in_flight:
                    assert sent_at is not None
                    for i, (window, other) in enumerate(((host, guest), (guest, host))):
                        if i not in delivered:
                            assert window.msgs.get(timeout=10) == (other.me, "0", marker)
                            delivered[i] = time.monotonic() - sent_at
                    report(f"Chat during download, slower direction {max(delivered.values()):.3f} s")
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
    large.write_bytes(os.urandom((4 if paired_large else 1) * 1024 * 1024))
    chat("Standard")
    if not paired_large:
        transfer("Standard", small)
        transfer("Standard-large", large)
    if compare:
        # Balance order effects on a single connection. Only suppress the
        # optional offer field. Same file, sender, receiver, and link policy.
        for i, advertise in enumerate((False, True, True, False)):
            name = ("Extended" if advertise else "Flow") if compare_lead else ("Flow" if advertise else "Legacy")
            transfer(name + "-" + str(i+1), large)
            assert host.peers.get(guest.me) == guest.peers.get(host.me) == "1"
        if paired_large:
            chat("After paired files")
            return
        advertise = True
        sustained = home / "sustained"
        sustained.write_bytes(os.urandom(4 * 1024 * 1024))
        transfer("Standard-sustained", sustained)
        chat("After sustained transfer")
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
    delay_requests = sys.argv[3:] == ["--delayed-lead"]
    compare_lead = delay_requests or sys.argv[3:] == ["--compare-lead"]
    paired_large = compare_lead or sys.argv[3:] == ["--compare-4m"]
    compare = paired_large or sys.argv[3:] == ["--compare"]
    if (not (len(sys.argv) == 3 or compare)
            or sys.argv[1] not in ("--offline", "--live-tor")
            or (delay_requests and sys.argv[1] != "--offline") or not __debug__):
        raise SystemExit("Run tests/peer_modes.py --offline|--live-tor out/bin/live [--compare|--compare-4m|--compare-lead|--delayed-lead]")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder, ExitStack() as stack:
        trial(Path(sys.argv[2]).resolve(strict=True), sys.argv[1] == "--live-tor", Path(folder), stack,
              compare=compare, paired_large=paired_large, compare_lead=compare_lead,
              delay_requests=delay_requests)
    report("PASS. Temporary peers closed.")
