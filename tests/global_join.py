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


def trial(exe, home, stack, restart=False):
    label = secrets.token_hex(16)
    base = 26000 + secrets.randbelow(4200)
    clients, chats, hubs = [], [], []
    environments = []
    route = "test0 00000000 00000000 0003 0 0 0\n"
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
        if restart:
            (folder / "lab-route").write_text(route)
            env["MT_LIVE_SESSION"] = "1"
            environments.append(env)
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

    if not restart:
        return
    assert mode(home / "1/control", b"TFC1\n")[0] == 1
    wait(lambda: mode(home / "1/control")[3:] == (0, 2)
         and mode(home / "2/control")[3:] == (1, 2), 15)
    for lost in ((0, 1), (1,)):
        # Drive only the fixture's private route file. Arti is really
        # restarted, the host network and all other programs are untouched.
        time.sleep(2)
        people = [w.me for w in chats]
        for i in lost:
            folder = home / str(i)
            assert not (folder / "global-return").exists()
            (folder / "lab-route").write_text("")
        time.sleep(3)
        back = stamp(f"Restoring simulated routes for {len(lost)} services")
        for i in lost:
            (home / str(i) / "lab-route").write_text(route)
        for i in lost:
            assert clients[i].wait(timeout=8) == 0
            hubs[i].close()
            chats[i].close()
            folder = home / str(i)
            (folder / "control").unlink(missing_ok=True)
            assert (folder / "global-return").stat().st_mode & 0o777 == 0o600
        time.sleep(3)  # systemd RestartSec
        for i in lost:
            clients[i] = subprocess.Popen([exe], cwd=home / str(i), env=environments[i],
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL)
            stack.callback(stop, clients[i])
        starting = set(lost)
        deadline = back + 200
        while starting and time.monotonic() < deadline:
            for i in list(starting):
                assert clients[i].poll() is None
                folder = home / str(i)
                control = folder / "control"
                if not control.is_socket():
                    continue
                assert not (folder / "global-return").exists()
                assert mode(control)[0] == int(i == 1)
                chats[i] = Window(control, "DESK")
                stack.callback(chats[i].close)
                assert chats[i].me == people[i]
                hubs[i] = Hub("global", control)
                stack.callback(hubs[i].close)
                hubs[i].tick()
                assert hubs[i].browser_gate()["web"]
                starting.remove(i)
                stamp(f"Client {i+1} restored Tor, identity, timing mode and web")
            time.sleep(.05)
        assert not starting
        seen = set()
        def reconnected():
            for i in lost:
                if i not in seen and "1" in chats[i].peers.values():
                    seen.add(i)
                    elapsed = time.monotonic() - back
                    stamp(f"Client {i+1} has a usable peer after {elapsed:.3f} s")
            return complete() and len(seen) == len(lost)
        wait(reconnected, 210)
        wait(lambda: mode(home / "1/control")[3:] == (0, 2)
             and mode(home / "2/control")[3:] == (1, 2), 15)
        elapsed = time.monotonic() - back
        stamp(f"Restored full mesh and cover flags after {elapsed:.3f} s")


if __name__ == "__main__":
    restart = sys.argv[3:] == ["--restart"]
    if (len(sys.argv) != 3 and not restart) or sys.argv[1] != "--live-tor" or not __debug__:
        raise SystemExit("Run tests/global_join.py --live-tor out/bin/live [--restart]")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder, ExitStack() as stack:
        trial(Path(sys.argv[2]).resolve(strict=True), Path(folder), stack, restart)
