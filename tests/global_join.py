"""Time Global discovery with three fresh services and an isolated test label."""
from contextlib import ExitStack
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

from live_social import Window
from peer_modes import mode, stop
from hub import Hub


def trial(exe, home, stack):
    label = secrets.token_hex(16)
    base = 26000 + secrets.randbelow(4200)
    clients, chats, hubs = [], [], []
    start = time.monotonic()
    ready, contacts = [], {}

    def stamp(label):
        now = time.monotonic()
        print(f"{now - start:.3f} s  {label}", flush=True)
        return now

    def wait(condition, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            assert all(p.poll() is None for p in clients)
            for hub in hubs:
                hub.tick()
            for i, chat in enumerate(chats):
                if i not in contacts and "1" in chat.peers.values():
                    contacts[i] = stamp(f"Client {i+1} has a usable peer")
            if condition():
                return
            time.sleep(.08)
        raise TimeoutError(f"Global peer counts {[len(w.peers) for w in chats]}")

    for index in range(3):
        folder = home / str(index)
        folder.mkdir(mode=0o700)
        env = dict(PATH=os.defpath, HOME=str(folder), TMPDIR=str(folder), MT_LAB=label,
                   MT_OFFSET=str(base + 4 * index), XDG_CACHE_HOME=str(folder / "cache"),
                   XDG_STATE_HOME=str(folder / "state"), XDG_DATA_HOME=str(folder / "data"))
        proc = subprocess.Popen([exe], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stack.callback(stop, proc)
        clients.append(proc)
        control = folder / "control"
        wait(control.is_socket, 195)
        ready.append(stamp(f"Tor ready on client {index+1}"))
        assert mode(control)[0] == 0
        hub = Hub("global", control)
        stack.callback(hub.close)
        hubs.append(hub)
        hub.tick()
        assert hub.browser_gate()["web"]
        chat = Window(control, "DESK")
        stack.callback(chat.close)
        chats.append(chat)
        if index == 0:
            # Keep the original comparison's deliberate publication head start.
            time.sleep(15)

    def complete():
        return len(contacts) == 3 and all(w.peers == {other.me: "1" for other in chats if other != w}
                   and len(h.public.relays) == 2 for w, h in zip(chats, hubs))

    wait(complete, 210)
    end = stamp("All three clients have two peers and two relay connections")
    print(f"First usable peer after second client ready  {min(contacts.values()) - ready[1]:.3f} s")
    print(f"Third client's first usable peer  {contacts[2] - ready[2]:.3f} s")
    print(f"Full connectivity after last Tor startup  {end - ready[2]:.3f} s", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--live-tor" or not __debug__:
        raise SystemExit("Run tests/global_join.py --live-tor out/bin/live")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder, ExitStack() as stack:
        trial(Path(sys.argv[2]).resolve(strict=True), Path(folder), stack)
