"""Reproducible private Files scheduling test. No sockets and no real sleeping."""
from contextlib import ExitStack
from pathlib import Path
import heapq
import itertools
import random
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import shelf


def run(payload, rtt, kib, lead=True, drop=None):
    """Deliver replies in order over a fixed-rate link with symmetric latency."""
    now = 0.0
    available = 0.0
    queue = []
    sequence = itertools.count()
    peak = 0
    requests = 0
    notices = []
    lost = False

    def at(when, callback):
        heapq.heappush(queue, (when, next(sequence), callback))

    def schedule(ms, callback):
        at(now + ms / 1000, callback)

    def send_request(peer, event):
        nonlocal requests, peak
        assert peer == "host" and event["t"] == "get"
        requests += 1
        p = reader.pending
        in_flight = p["asked"] - p["received"]
        peak = max(peak, in_flight)
        assert in_flight <= (shelf.PIPELINE if lead else shelf.MAX_AHEAD) * shelf.SPAN
        at(now + rtt / 2, lambda: publisher.receive("reader", event))

    def send_data(peer, event):
        nonlocal available, lost
        assert peer == "reader"
        if event["t"] == "offer":
            if not lead:
                event = {k: v for k, v in event.items() if k != "lead"}
            reader.receive("host", event)
            return
        assert event["t"] == "data"
        size = min(shelf.CHUNK, len(payload) - event["offset"])
        available = max(now, available) + size / (kib * 1024)
        if event["offset"] == drop and not lost:
            lost = True
        else:
            at(available + rtt / 2, lambda: reader.receive("host", event))

    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(shelf, "time", SimpleNamespace(monotonic=lambda: now)))
        source, out = folder / "source", folder / "verified"
        source.write_bytes(payload)
        publisher = shelf.Shelf(send_data, notices.append, schedule)
        reader = shelf.Shelf(send_request, notices.append, schedule)
        fid = publisher.publish(source, "reader")
        reader.request(("host", fid), out)
        while reader.pending:
            assert queue and now < 300, (now, requests, reader.pending["received"])
            now, _, fn = heapq.heappop(queue)
            fn()
        assert drop is None or lost
        assert out.read_bytes() == payload
        return now, requests, peak


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions to check file integrity")
    data = random.Random(42).randbytes(4 * 1024 * 1024)
    for rtt in (.1, .3, .6, 1.0, 1.4):
        for kib in (256, 768, 1600):
            base, extended = [run(data, rtt, kib, lead) for lead in (False, True)]
            assert base[1] == extended[1] == 43
            assert extended[0] <= base[0] + .01
            print(f"{rtt*1000:4.0f} ms RTT, {kib:4} KiB/s link, "
                  f"{4096/base[0]:6.1f} to {4096/extended[0]:6.1f} KiB/s, "
                  f"{base[0]/extended[0]:.2f}x, {extended[1]} requests each")
