"""Live Tor test. Three temporary nodes, no public mesh participation."""
import contextlib
import os
from pathlib import Path
import queue
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

started = time.monotonic()


def report(message):
    print(round(time.monotonic() - started), message, flush=True)


def wait_for(condition, seconds, detail):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(.25)
    raise AssertionError(detail)


class Window:
    def __init__(self, path, mode):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(str(path))
        self.f = self.s.makefile("rb")
        self.peers = {}
        self.msgs = queue.Queue()
        self.sent = queue.Queue()
        self.s.sendall((mode + "\n").encode())
        line = self.f.readline(256).decode().rstrip("\n").split("\t")
        assert line[0] == "READY"
        self.me, self.invite = line[1:]
        threading.Thread(target=self.reader, daemon=True).start()

    def reader(self):
        for raw in self.f:
            fields = raw.decode().rstrip("\n").split("\t")
            if fields[0] == "PEERS":
                self.peers = dict(item.split(":") for item in fields[1].split())
            elif fields[0] == "TX":
                self.sent.put(tuple(map(int, fields[2:])))
            elif fields[0] == "IN":
                self.msgs.put(tuple(fields[1:]))

    def post(self, destination, payload):
        self.s.sendall(f"1\t{destination}\t{payload}\n".encode())
        return self.sent.get(timeout=10)

    def close(self):
        if self.s.fileno() != -1:
            with contextlib.suppress(OSError):
                self.s.shutdown(socket.SHUT_RDWR)
            self.s.close()
            self.f.close()


def trial(exe, work, resources):
    label = secrets.token_hex(16)

    def start(name, offset):
        home = work / name
        home.mkdir(mode=0o700)
        env = dict(HOME=str(home), PATH=os.environ["PATH"], TMPDIR=str(home),
                   XDG_STATE_HOME=str(home / "state"), XDG_DATA_HOME=str(home / "data"),
                   XDG_CACHE_HOME=str(home / "cache"), MT_LAB=label, MT_OFFSET=str(offset))
        child = subprocess.Popen([exe], env=env, cwd=home, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)

        @resources.callback
        def cleanup():
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()

        return home / "control"

    def window(path, mode):
        wait_for(path.is_socket, 195, "daemon did not bootstrap")
        w = Window(path, mode)
        resources.callback(w.close)
        return w

    first = start("a", 35400)
    a = window(first, "DESK")
    assert a.post("*", "no peers") == (0, 0)
    host = window(first, "ROOM\nNEW")
    assert host.invite and not a.invite and host.me != a.me
    report("New room ready. Sending to an empty network was rejected.")
    time.sleep(32)
    second = start("b", 35410)
    third = start("c", 35420)
    b = window(second, "DESK")
    c = window(third, "DESK")
    bob = window(second, "ROOM\nJOIN " + host.invite)
    carol = window(third, "ROOM\nJOIN " + host.invite)
    other = window(third, "ROOM\nNEW")
    room = [host, bob, carol]
    global_mesh = [a, b, c]

    def mesh_ready(group):
        return all(w.peers == {p.me: "1" for p in group if p != w} for w in group)

    wait_for(lambda: mesh_ready(room), 230, "private peer discovery")
    report("Three private peers linked. All peer addresses differ from global identities.")
    assert not other.peers and {p.me for p in room}.isdisjoint(p.me for p in global_mesh)
    for group, note in [(room, "Private"), (global_mesh, "Global")]:
        wait_for(lambda: mesh_ready(group), 220, note + " discovery")
        source, recipient, excluded = group
        nonce = secrets.token_hex(20)
        assert source.post(recipient.me, nonce) == (1, 1)
        assert recipient.msgs.get(timeout=20) == (source.me, "1", nonce)
        assert source.post("ff" * 16, nonce) == (0, 0)
        assert source.post("*", nonce + "all") == (2, 2)
        for peer in group[1:]:
            assert peer.msgs.get(timeout=20) == (source.me, "0", nonce + "all")
        time.sleep(1)
        assert all(w.msgs.empty() for w in room + global_mesh + [other])
        report(note + " direct message, stale address rejection and group delivery passed.")
    host.close()
    wait_for(lambda: bob.peers == {carol.me: "1"} and carol.peers == {bob.me: "1"},
             125, "private host departure")
    payload = secrets.token_hex(16000)
    assert carol.post(bob.me, payload) == (1, 1)
    assert bob.msgs.get(timeout=30) == (carol.me, "1", payload)
    assert not other.peers
    report("Surviving private peers transferred a 32,000-byte frame without the host.")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--live-tor" or not __debug__:
        sys.exit("Run python3 tests/live_social.py --live-tor out/bin/live")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as path, contextlib.ExitStack() as stack:
        trial(Path(sys.argv[2]).resolve(), Path(path), stack)
    report("PASS. All temporary services closed.")
