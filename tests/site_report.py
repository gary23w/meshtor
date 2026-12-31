"""Summarize the Tor page and discovery measurements. No network or VM access."""
import csv
from pathlib import Path
from statistics import median

DOCS = Path(__file__).resolve().parents[1] / "docs"


def rows(name):
    with (DOCS / ("site-" + name + ".csv")).open(encoding="ascii", newline="") as handle:
        return [{key: int(value) if value.lstrip("-").isdigit() else value for key, value in row.items()}
                for row in csv.DictReader(handle)]


def summarize(version):
    nodes = [r for r in rows("discovery") if r["version"] == version]
    print(version, "discovery ms from desktop, first and second neighbor",
          median(r["first_ms"] for r in nodes), median(r["two_ms"] for r in nodes))
    browsing = [r for r in rows("browsing") if r["version"] == version]
    images = [r for r in rows("images") if r["version"] == version and r["test"] == "images"
              and r["mode"] != "declined"]
    for site in ("torweb", "onion", "tor", "images"):
        group = images if site == "images" else [r for r in browsing if r["site"] == site]
        ok = [r for r in group if r["guard"] and (r["ok"] and r["paint"] and r["images"] ==
              (2 if r["mode"] == "origin" else 20) if site == "images" else r["valid"])]
        sizes = [r["rx_bytes"] + r["tx_bytes"] for r in group]
        first = [r["readable_ms"] for r in ok if r["readable_ms"] >= 0]
        print(version, site, len(ok), len(group), median(first) if first else "-",
              median(r["elapsed_ms"] for r in ok) if ok else "-", max(r["elapsed_ms"] for r in group),
              median(sizes), sum(sizes))


if __name__ == "__main__":
    print("Build, site, passed, attempts, median readable ms, median end ms, max ms, median bytes, total bytes")
    for build in ("before", "after"):
        summarize(build)
    for r in rows("setup"):
        if r["test"] != "images":
            continue
        print("Get images, VM", r["vm"], r["elapsed_ms"], "ms,", r["rx_bytes"] + r["tx_bytes"], "bytes")
