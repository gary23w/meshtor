"""Summarize sanitized first-visit observations locally, with no guest access."""
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[1] / "docs/first-visit.csv"


def records():
    with DATA.open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            yield {k: int(v) if v.lstrip("-").isdigit() else v or None for k, v in row.items()}


def summary(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["site"], row["suppliers"], row["version"]].append(row)
    for key, samples in groups.items():
        ok = [r for r in samples if r["valid"] and r["guard"] != 0 and r["paint"] != 0]
        if not ok:
            print(*key, 0, "of", len(samples))
            continue
        read = [r["readable_ms"] for r in ok if r["readable_ms"] and r["readable_ms"] > 0]
        traffic = [r["rx_bytes"]+r["tx_bytes"] for r in ok]
        print(*key, len(ok), "of", len(samples), "readable ms", median(read) if read else "-",
              "load ms", median(r["elapsed_ms"] for r in ok), "bytes", median(traffic),
              "contributors", [r["contributors"] for r in ok if r["contributors"]])


def initial(rows):
    # Pair each reader 1 setup with its immediately following visit. The
    # setup excludes human decision time and launching another browser.
    setup = None
    pairs = defaultdict(list)
    for r in rows:
        if r["guest"] != 1:
            continue
        if r["site"] == "subscribe":
            setup = r if r["valid"] else None
        elif r["site"] == "saved" and setup:
            if r["valid"] and r["paint"] and r["guard"]:
                pairs[setup["version"], setup["suppliers"]].append((setup["elapsed_ms"] + r["readable_ms"],
                    setup["elapsed_ms"] + r["elapsed_ms"],
                    sum(a["rx_bytes"] + a["tx_bytes"] for a in (setup, r))))
            setup = None
    for k, group in pairs.items():
        print("including setup", *k, "providers", len(group), "pairs, readable ms, load ms, bytes",
              *map(median, zip(*group)))


if __name__ == "__main__":
    rows = list(records())
    summary(rows)
    initial(rows)
