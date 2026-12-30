"""Recompute the preview tables and signed index frame sizes. No network access."""
import csv
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tests"))
import pages
MAX = 2 * 1024 * 1024  # Historical Atlas fixture
from test_library import Collections, file


def rows(filename):
    with (ROOT / "docs" / filename).open(newline="") as f:
        return list(csv.DictReader(f))


def discovery():
    data = rows("atlas-discovery.csv")
    print("mode stage peers first_ms connected_ms first_boot_ms connected_boot_ms")
    for mode, peers in (("global-test", "2"), ("private", "1"), ("private", "2")):
        for stage in (("before", "interim", "after") if mode == "global-test" else ("before", "after")):
            sample = [r for r in data if (r["stage"], r["mode"], r["peers"]) == (stage, mode, peers)]
            assert len(sample) == int(peers)+1 and all(r["end"] == peers for r in sample)
            print(mode, stage, peers, *(median(int(r[k]) for r in sample) for k in ("first", "all", "boot", "bootall")))


def web():
    data = rows("atlas-web.csv")
    assert all(r["guard"] == "1" and r["peers"] == r["observed"] for r in data)
    checks = [r for r in data if r["site"] == "tor"]
    print("Tor checks", sum(int(r["ok"]) for r in checks), "of", len(checks))

    def total(r):
        return int(r["rx"]) + int(r["tx"])

    print("site stage completed attempts visible_ms elapsed_ms visible_bytes full_bytes all_bytes incomplete_bytes")
    for name in ("torweb", "onion", "debian", "debonion", "1", "2", "all"):
        for stage in ("before", "after"):
            sample = [r for r in data if r["stage"] == stage and r["site"] != "tor"
                      and name in (r["site"], r["peers"], "all")]
            ok = [r for r in sample if r["ok"] == "1"]
            print(name, stage, len(ok), len(sample), median(int(r["visible"]) for r in ok),
                  median(int(r["elapsed"]) for r in ok), median(int(r["rxAtText"])+int(r["txAtText"]) for r in ok),
                  median(map(total, ok)), sum(map(total, sample)), sum(total(r) for r in sample if r["ok"] != "1"))


def frames():
    case = Collections()
    case.setUp()
    body = case.raw + (MAX-len(case.raw))*b"x"
    case.tx.change(case.key, True, dict(action="publish", public=True, title="Guide", files=[file("hello.deb", body)]))
    first = case.index()
    case.receive(first)
    repeat = case.index("b"*32)
    case.receive(repeat)
    full = len(first) + len(pages.wire(["get", "a"*32]))
    known = len(repeat) + len(pages.wire(["get", "b"*32, *case.rx.known("owner")]))
    print("2 MiB collection index and request bytes", full, known)


if __name__ == "__main__":
    discovery()
    web()
    frames()
