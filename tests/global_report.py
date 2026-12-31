"""Summarize anonymous live Tor observations. No network or guest access."""
import csv
from pathlib import Path
from statistics import median

DOCS = Path(__file__).resolve().parents[1] / "docs"


def records(name):
    with (DOCS / name).open(encoding="ascii", newline="") as f:
        return [{k: int(v) if v.lstrip("-").isdigit() else v for k, v in row.items()}
                for row in csv.DictReader(f)]


def web_table(rows):
    for site in ("torweb", "onion", "tor"):
        for stage in (0, 1, 2, 3, "all"):
            for version in ("before", "intermediate", "after"):
                subset = [r for r in rows if r["site"] == site and r["version"] == version
                          and (stage == "all" or r["stage"] == stage)]
                if not subset:
                    continue
                ok = [r for r in subset if r["valid"] == r["guard"] == 1]
                read = [r["readable_ms"] for r in ok if r["readable_ms"] >= 0]
                changed = sum(r["peers"] != r["stage"] or r["end_peers"] != r["stage"] for r in subset)
                print(site, stage, version, len(ok), len(subset), changed,
                      median(read) if read else "-", median(r["elapsed_ms"] for r in ok) if ok else "-",
                      median(r["rx_bytes"] for r in subset), median(r["tx_bytes"] for r in subset))


def transfers(rows):
    for version in ("text", "binary"):
        for count in (1, 2, 3):
            trials = [r for r in rows if r["version"] == version and r["providers"] == count
                      and r["role"] == "reader"]
            if not trials:
                continue
            print(version, count, len(trials), min(r["contributors"] for r in trials),
                  median(r["readable_ms"] for r in trials), median(r["complete_ms"] for r in trials),
                  median(r["rx_bytes"] + r["tx_bytes"] for r in trials))
        replicas = [r for r in rows if r["version"] == version and r["role"] == "replica"]
        print(version, "replica setup bytes", sum(r["rx_bytes"] + r["tx_bytes"] for r in replicas))


def concurrent(rows):
    for count in (1, 2, 4):
        visits = [r for r in rows if r["providers"] == count and r["role"] != "replica"]
        slowest = [max(r["complete_ms"] for r in visits if r["batch"] == i)
                   for i in sorted({r["batch"] for r in visits})]
        if visits:
            print(count, len(visits), len(slowest), max(r["contributors"] for r in visits),
                  median(r["readable_ms"] for r in visits), median(r["complete_ms"] for r in visits),
                  median(slowest), median(r["rx_bytes"] + r["tx_bytes"] for r in visits))


if __name__ == "__main__":
    print("Site, peers, build, passed, attempts, peer changes, readable ms, end ms, RX bytes, TX bytes")
    web_table(records("global-browsing.csv"))
    print("Format, sources, trials, minimum contributors, readable ms, end ms, combined bytes")
    transfers(records("global-transfers.csv"))
    print("Providers, visits, rounds, max contributors, readable ms, end ms, slowest in round ms, combined bytes")
    concurrent(records("global-demand.csv"))
