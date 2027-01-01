"""Exercise the Global browser gateway against the Tor Project's HTTPS check.
Deliberately delay the first TLS exchange locally. Never log exit addresses.
"""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import http.client
import io
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from hub import Hub

HOST = "check.torproject.org"


def check_exit(port, delay=None):
    """One TLS session and one GET. The optional pause splits a valid ClientHello."""
    with socket.create_connection(("127.0.0.1", port), timeout=48) as s:
        s.sendall(b"\x05\x01\x00")
        assert s.recv(2, socket.MSG_WAITALL) == b"\x05\x00"
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(HOST)]) + HOST.encode() + b"\x01\xbb")
        assert s.recv(10, socket.MSG_WAITALL)[:2] == b"\x05\x00"
        incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        tls = ssl.create_default_context().wrap_bio(incoming, outgoing, server_hostname=HOST)

        def run(operation):
            nonlocal delay
            while True:
                try:
                    return operation()
                except ssl.SSLWantReadError:
                    chunk = outgoing.read()
                    if delay is not None:
                        assert chunk
                        s.sendall(chunk[:1])
                        delay()
                        delay = None
                        chunk = chunk[1:]
                    s.sendall(chunk)
                    data = s.recv(16384)
                    if data:
                        incoming.write(data)
                    else:
                        incoming.write_eof()

        run(tls.do_handshake)
        request = f"GET /api/ip HTTP/1.1\r\nHost: {HOST}\r\nConnection: close\r\n\r\n".encode()
        assert tls.write(request) == len(request)
        s.sendall(outgoing.read())
        response = bytearray()
        while True:
            try:
                part = run(lambda: tls.read(16384))
            except ssl.SSLEOFError:
                break
            if not part:
                break
            response.extend(part)
            assert len(response) < 65536
        with http.client.HTTPResponse(SimpleNamespace(makefile=lambda mode: io.BytesIO(response))) as r:
            r.begin()
            assert r.status == 200, r.status
            result = json.loads(r.read())
            assert result["IsTor"] is True and result["IP"]
            return result["IP"]


def client(exe, home, cleanup, label, offset):
    home.mkdir(mode=0o700)
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TMPDIR=str(home),
               XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"),
               XDG_CACHE_HOME=str(home / "cache"), MT_LAB=label, MT_OFFSET=str(offset))
    service = subprocess.Popen([exe], env=env, cwd=home, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)

    @cleanup.callback
    def stop():
        if service.poll() is None:
            service.terminate()
            try:
                service.wait(5)
            except subprocess.TimeoutExpired:
                service.kill()
                service.wait()

    control = home / "control"
    until = time.monotonic() + 195
    while not control.is_socket():
        assert time.monotonic() < until and service.poll() is None
        time.sleep(.2)
    hub = Hub("global", control)
    cleanup.callback(hub.close)
    hub.tick()
    assert hub.browser_gate()["web"]
    return hub


def trial(exe, work, cleanup, with_peer):
    label = secrets.token_hex(18)
    offset = 24000 + secrets.randbelow(16000)
    hub = client(exe, work / "reader", cleanup, label, offset)
    provider = None

    fetch_started = None
    measured = {}

    def wait_for(condition, seconds):
        start = time.monotonic()
        while time.monotonic() - start < seconds:
            if provider:
                provider.tick()
            hub.tick()
            if fetch_started is not None:
                if hub.board.prefix and "first" not in measured:
                    measured["first"] = time.monotonic() - fetch_started
                if hub.board.complete and "full" not in measured:
                    measured["full"] = time.monotonic() - fetch_started
            assert len(hub.public.peers) <= int(with_peer)
            if condition():
                return time.monotonic() - start
            time.sleep(.04)
        raise AssertionError("Timed out waiting for Global")

    if with_peer:
        time.sleep(20)
        provider = client(exe, work / "supplier", cleanup, label, offset+5)
        wait_for(lambda: bool(hub.public.link_costs and provider.public.link_costs), 270)
        text = "Concurrent verified page. " * 8900
        provider.board.change_public(dict(action="global-publish", title="Lab", public=True, body=text))
        wait_for(lambda: bool(hub.board.listings), 45)
    owner = cleanup.enter_context(socket.socket(socket.AF_UNIX))
    owner.settimeout(5)
    owner.connect(str(hub.control))
    owner.sendall(f"WEBX\n{hub.generation} strict {HOST} 443\n".encode())
    reply = cleanup.enter_context(owner.makefile("rb"))
    port = int(reply.readline(8))
    assert reply.read(1) == b"R"
    print("Global Web session ready. Neighbors", len(hub.public.peers), flush=True)

    # Keep the two portals ticking during both browser requests. Otherwise
    # the test itself delays the first verified block until HTTPS finishes.
    paused, resume = Event(), Event()
    def pause():
        paused.set()
        assert resume.wait(12), "browser reservation not observed"

    pool = cleanup.enter_context(ThreadPoolExecutor(max_workers=1))
    assert not hub.public.web_busy
    first_request = pool.submit(check_exit, port, pause)
    try:
        wait_for(lambda: paused.is_set() or first_request.done(), 50)
        if not paused.is_set():
            first_request.result()
            raise AssertionError("missing TLS exchange")
        elapsed = wait_for(lambda: hub.public.web_busy, 7)
        print("Delayed first TLS exchange. Local bandwidth reservation after %.3f s" % elapsed,
              flush=True)
        if provider:
            fetch_started = time.monotonic()
            hub.board.change_public(dict(action="global-fetch", id=provider.board.key))
            hub.tick()
            assert len(hub.board.pending) == 4 and hub.board.window == 4
            print("Concurrent Global transfer limited to four pending blocks.", flush=True)
    finally:
        resume.set()
    wait_for(first_request.done, 55)
    first = first_request.result()
    print("The original TLS connection completed and the Tor check passed.", flush=True)
    second_request = pool.submit(check_exit, port)
    elapsed = wait_for(second_request.done, 55)
    second = second_request.result()
    print("Next HTTPS request passed the Tor check in %.3f s" % elapsed, flush=True)
    # A different exit is sufficient evidence of a change. Tor can also pick
    # the same exit for distinct circuits, which is inconclusive here.
    if first == second:
        raise AssertionError("Inconclusive. Both connections used the same exit.")
    print("Different exit observed on the same browser lease.", flush=True)
    wait_for(lambda: not hub.public.web_busy, 10)
    if provider:
        wait_for(lambda: hub.board.complete, 70)
        assert hub.board.prefix == text
        before = hub.board.attempts.copy()
        start = time.monotonic()
        again = hub.board.change_public(dict(action="global-read", id=provider.board.key))
        local_ms = (time.monotonic() - start) * 1000
        assert again["text"] == text and before == hub.board.attempts
        print(f"Signed page {len(text)} B, first verified text {measured['first']:.3f} s, "
              f"complete {measured['full']:.3f} s, reread in memory {local_ms:.3f} ms.", flush=True)
    hub.record["web"] = False
    hub.routes()
    assert not hub.browser_gate()["web"] and reply.read(1) == b""
    print("Bandwidth restored and web revocation closed the lease.", flush=True)


if __name__ == "__main__":
    if (len(sys.argv) < 3 or sys.argv[1] != "--live-tor"
            or sys.argv[3:] not in ([], ["--with-peer"]) or not __debug__):
        sys.exit("Run python3 tests/live_global_web.py --live-tor out/bin/live [--with-peer]")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as path, ExitStack() as cleanup:
        trial(Path(sys.argv[2]).resolve(), Path(path), cleanup, "--with-peer" in sys.argv)
    print("PASS. Temporary clients and state removed.")
