"""Pause the fastest of two Global providers on a disposable three-node Tor mesh."""
from contextlib import ExitStack, suppress
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from bulletins import Board
from hub import Stream


def trial(exe, work, cleanup):
    label = secrets.token_hex(18)
    offset = 22000 + secrets.randbelow(16000)
    children, links = {}, {}
    boards = [Board() for _ in range(3)]
    reader, origin, copy = boards

    def launch(i):
        folder = work / str(i)
        folder.mkdir(mode=0o700)
        env = dict(HOME=str(folder), PATH=os.environ["PATH"], TMPDIR=str(folder),
                   XDG_STATE_HOME=str(folder / "state"), XDG_DATA_HOME=str(folder / "data"),
                   XDG_CACHE_HOME=str(folder / "cache"), MT_LAB=label, MT_OFFSET=str(offset+5*i))
        child = subprocess.Popen([exe], env=env, cwd=folder, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        children[i] = child

        @cleanup.callback
        def stop():
            if child.poll() is None:
                child.send_signal(signal.SIGCONT)
                child.terminate()
                try:
                    child.wait(6)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()

    def until(condition, limit):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            for i, child in children.items():
                assert child.poll() is None, ("service exited", i, child.returncode)
                path = work / str(i) / "control"
                if i not in links and path.is_socket():
                    links[i] = Stream(path, "FIND")
                    cleanup.callback(links[i].close)
                if i not in links:
                    continue
                stream = links[i]
                now = time.monotonic()
                for peer, flag, body in stream.lines():
                    if flag == "1":
                        # The resumed provider may send late, already verified pieces.
                        with suppress(ValueError):
                            boards[i].receive_public(stream, peer, body, now)
                assert len(stream.peers) <= 2
                boards[i].tick(stream, now)
            if condition():
                return
            time.sleep(.04)
        raise AssertionError(f"Timed out after {limit} seconds")

    launch(0)
    until(lambda: 0 in links, 190)
    time.sleep(20)
    launch(1)
    launch(2)
    until(lambda: len(links) == 3 and all(len(s.link_costs) == 2 for s in links.values()), 320)
    # In this triangle the identity missing from each peer list is its own.
    members = set.union(*(s.peers for s in links.values()))
    assert len(members) == 3
    ids = {i: (members - s.peers).pop() for i, s in links.items()}
    print("All three clients measured both links.", flush=True)
    text = "Global delivery test. " * 980
    origin.change_public(dict(action="global-publish", title="Two sources", public=True, body=text))
    until(lambda: ids[1] in copy.listings, 45)
    copy.change_public(dict(action="global-fetch", id=origin.key))
    until(lambda: copy.complete, 60)
    assert copy.prefix == text
    copy.change_public(dict(action="global-share", id=origin.key, enabled=True))
    until(lambda: len(reader.listings) == 2 and len(reader.link_costs) == 2
          and max(reader.link_costs.values()) < 6, 60)
    first = min((1, 2), key=lambda i: reader.link_costs[ids[i]])
    other = 3 - first
    print("Initial link costs (s)", reader.link_costs[ids[first]], reader.link_costs[ids[other]],
          flush=True)
    children[first].send_signal(signal.SIGSTOP)
    reader.change_public(dict(action="global-fetch", id=origin.key))
    start = time.monotonic()
    reader.tick(links[0], start)
    assert {job[0] for job in reader.pending.values()} == {ids[first]}
    until(lambda: reader.complete or any(p == ids[other] for p, _, _ in reader.pending.values()), 17)
    print("Switched after %.3f s" % (time.monotonic() - start), flush=True)
    until(lambda: reader.complete, 28)
    assert reader.prefix == text and reader.used == {ids[other]}
    assert max(reader.attempts.values()) <= 3
    print("Verified %d bytes in %.3f s" % (len(text), time.monotonic() - start), flush=True)
    until(lambda: reader.link_costs.get(ids[first]) == float("inf") or ids[first] not in links[0].peers, 33)
    children[first].send_signal(signal.SIGCONT)
    until(lambda: reader.link_costs.get(ids[first], float("inf")) < 6, 90)
    assert reader.prefix == text
    print("Resumed provider usable again.", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--live-tor" or not __debug__:
        sys.exit("Run python3 tests/live_quality.py --live-tor out/bin/live")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as path, ExitStack() as cleanup:
        trial(Path(sys.argv[2]).resolve(), Path(path), cleanup)
    print("PASS. Temporary clients and state removed.")
