"""Two isolated nodes. No interaction with production discovery."""
import contextlib
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from hub import Hub, Problem
from live_social import Window, report, wait_for


def dns(port, name):
    q = b"\x00\x03\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
    for part in name.split("."):
        q += bytes([len(part)]) + part.encode()
    q += b"\x00\x00\x01\x00\x01"
    with socket.socket(type=socket.SOCK_DGRAM) as s:
        s.settimeout(2)
        s.sendto(q, ("127.0.0.1", port))
        r = s.recv(550)
        return r[3] & 15, r[7]


def trial(exe, offline, work, resources):
    lab = secrets.token_hex(16)
    port = 30000 + secrets.randbelow(10000)
    hubs = []

    def node(name, base):
        home = work / name
        home.mkdir(mode=0o700)
        env = dict(HOME=str(home), PATH=os.environ["PATH"], TMPDIR=str(home),
                   XDG_STATE_HOME=str(home / "state"), XDG_CACHE_HOME=str(home / "cache"),
                   XDG_DATA_HOME=str(home / "data"), MT_LAB=lab, MT_OFFSET=str(base),
                   MT_LAN_PORT=str(port + 20))
        if offline:
            env["MT_OFFLINE"] = "1"
        p = subprocess.Popen([exe], env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        @resources.callback
        def finish():
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()

        path = home / "control"
        wait_for(lambda: path.is_socket() or p.poll() is not None, 195, "transport timeout")
        assert p.poll() is None
        hub = Hub("offline" if offline else "global", path)
        hubs.append(hub)
        resources.callback(hub.close)
        hub.tick()
        assert hub.state()["connected"]
        assert hub.browser_gate()["web"] == (not offline)
        for local_port in (base + 1, base + 2):
            with socket.socket() as sock:
                assert (sock.connect_ex(("127.0.0.1", local_port)) == 0) == (not offline)
        report(name + " ready")
        return hub

    def change(hub, action, **args):
        return hub.change(dict(action=action, generation=hub.generation, **args))

    def until(condition, seconds=30):
        def step():
            for hub in hubs:
                hub.tick()
            return condition()
        wait_for(step, seconds, "Internet condition timed out")

    a = node("host", port)
    password = secrets.token_urlsafe(18)
    change(a, "create", title="Lab network", color="mint", listed=not offline, password=password)
    change(a, "put", name="pump.mesh", label="Pump", body="idle")
    invite = change(a, "invite")["token"]
    until(lambda: a.state()["ready"])
    assert dns(port, "pump.mesh") == (0, 1)
    assert dns(port, "example.com") == (5, 0)
    if not offline:
        time.sleep(30)
    b = node("visitor", port + 4)
    assert dns(port + 4, "pump.mesh") == (3, 0)
    if not offline:
        chat = Window(b.control, "DESK")
        resources.callback(chat.close)
        until(lambda: bool(b.state()["directory"]), 285)
        assert chat.msgs.empty()
        assert b.state()["directory"][0]["locked"]
        assert "pump" not in str(b.state()["directory"])
        report("Signed Global listing arrived without a chat message")
    else:
        for base in (port, port + 4):
            with socket.socket() as sock:
                assert sock.connect_ex(("127.0.0.1", base+1)) != 0
    args = {"token": invite, "address": "127.0.0.1"} if offline else {"id": a.active}
    try:
        change(b, "join", password="definitely incorrect", **args)
        raise AssertionError("accepted a wrong password")
    except Problem:
        assert b.active == "global"
    if not offline:
        # Hold an accepted SOCKS handshake open through the switch. The
        # previously allowed stream must not finish on the private Internet.
        proxy = resources.enter_context(socket.create_connection(("127.0.0.1", port+5), 3))
        proxy.sendall(b"\x05\x01\x00")
        assert proxy.recv(2, socket.MSG_WAITALL) == b"\x05\x00"
    change(b, "join", password=password, **args)
    if not offline:
        assert proxy.recv(1) == b""
        report("The switch closed the previous web session")
    assert dns(port+4, "example.com") == (5, 0)
    until(lambda: b.view is not None, 30 if offline else 220)
    assert b.view["pages"]["pump.mesh"]["body"] == "idle"
    assert dns(port+4, "pump.mesh") == (0, 1)
    report("Password gate, signed owner page and private DNS passed")
    change(b, "preferences", start="pump.mesh", alias="My lab", web=True)
    assert b.browser_gate()["web"] == (not offline)
    if not offline:
        with socket.create_connection(("127.0.0.1", port + 5), 3) as proxy:
            proxy.sendall(b"\x05\x01\x00")
            assert proxy.recv(2, socket.MSG_WAITALL) == b"\x05\x00"
    change(b, "preferences", start="pump.mesh", alias="My lab", web=False)
    assert not b.browser_gate()["web"]
    assert dns(port + 4, "example.com") == (5, 0)
    report("Web policy followed preferences while the private room stayed connected")
    change(a, "put", name="pump.mesh", label="Pump", body="running")
    until(lambda: b.view and b.view["pages"]["pump.mesh"]["body"] == "running", 45)
    assert b.state()["start"] == "pump.mesh"
    change(b, "switch", id="global")
    assert b.view is None and not b.room
    assert dns(port + 4, "pump.mesh") == (3, 0)
    until(lambda: a.state()["peers"] == 0, 45)
    change(a, "forget", id=a.active)
    assert dns(port, "pump.mesh") == (3, 0)
    report("Updates, custom landing, departure and name removal passed")
    assert dns(port, "home.mesh") == (0, 1)
    if not offline:
        # Both peers are back on Global. The public board needs only FIND.
        until(lambda: all(h.public and h.public.ready and h.public.capable for h in hubs), 120)
        # Fresh synthetic text spans two page blocks and several masked records.
        body = "Lab page over Global peers " + secrets.token_hex(12 * 1024)
        change(a, "global-publish", title="Field notes", body=body, public=True)
        key = a.state()["board"]["current"]["id"]
        until(lambda: any(item["id"] == key for item in b.state()["board"]["items"]), 90)
        start = time.monotonic()
        change(b, "global-fetch", id=key)
        try:
            until(lambda: bool(b.board.prefix), 60)
            first = time.monotonic() - start
            assert body.startswith(b.board.prefix)
            until(lambda: b.state()["board"]["current"]["complete"], max(1, 60 - first))
            elapsed = time.monotonic() - start
        except AssertionError:
            # Counters only. Do not log peer identities, credentials or content.
            report(f"Global transfer stalled. Uploaded {a.board.uploaded} bytes, "
                   f"received {len(b.board.blocks)} blocks, {len(b.board.offers)} offers, "
                   f"{len(b.board.pending)} pending, {sum(b.board.attempts.values())} requests")
            raise
        assert change(b, "global-read", id=key, offset=0)["text"] == body
        assert all(h.browser_gate()["web"] for h in hubs)
        report(f"Global page {len(body)} B with both web gateways available, "
               f"first verified text {first:.3f} s, complete {elapsed:.3f} s")
    a.close()
    wait_for(lambda: dns(port, "home.mesh") == (3, 0), 5, "stale zone after portal disconnect")
    assert dns(port, "example.com") == (5, 0)
    report("Gateway failed closed when the page service exited")


if __name__ == "__main__":
    modes = ("--offline", "--live-tor")
    if len(sys.argv) != 3 or sys.argv[1] not in modes or not __debug__:
        raise SystemExit("Choose " + ", ".join(modes) + " followed by the path to live")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as directory, contextlib.ExitStack() as stack:
        trial(Path(sys.argv[2]).resolve(), sys.argv[1].endswith("offline"), Path(directory), stack)
