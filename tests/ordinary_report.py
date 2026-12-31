"""Summarize first visits grouped by observed direct Global neighbors."""
import csv
from pathlib import Path
from statistics import median

DOCS = Path(__file__).resolve().parents[1] / "docs"


def read(name):
    with (DOCS / name).open(encoding="ascii", newline="") as stream:
        return [{k: int(v) if v.lstrip("-").isdigit() else v or None for k, v in row.items()}
                for row in csv.DictReader(stream)]


def report(records):
    visits = {(r["version"], r["guest"], r["stage"], r["round"], r["site"]) for r in records}
    expected = {(version, guest, stage, trial, site)
                for version in ("before", "after") for guest in (1, 2)
                for stage in (1, 2, 3) for trial in (1, 2)
                for site in ("torweb", "onion", "tor")}
    if visits != expected or len(records) != len(expected):
        raise ValueError("Missing, duplicate or unexpected visit")
    for row in records:
        if not (0 <= row["read_rx"] <= row["rx"] and 0 <= row["read_tx"] <= row["tx"]):
            raise ValueError("Invalid interface counters")
    print("site peers build valid attempted changed release_ms readable_ms complete_ms read_bytes total_bytes")
    for site in ("torweb", "onion", "tor"):
        for stage in (1, 2, 3, "all"):
            for version in ("before", "after"):
                sample = [r for r in records if r["site"] == site and r["version"] == version
                          and (stage == "all" or r["stage"] == stage)]
                if not sample:
                    continue
                ok = [r for r in sample if r["valid"] and r["sandbox"] and r["event"] == -1
                      and r["committed"] and r["loaded"]]
                read = [r for r in ok if r["readable_ms"] and r["readable_ms"] > 0]
                changed = sum(r["stage"] != r["peers"] or r["stage"] != r["end_peers"] for r in sample)
                print(site, stage, version, len(ok), len(sample), changed,
                      median(r["release_ms"] for r in ok) if ok else "-",
                      median(r["readable_ms"] for r in read) if read else "-",
                      median(r["load_ms"] for r in ok) if ok else "-",
                      median(r["read_rx"] + r["read_tx"] for r in read) if read else "-",
                      median(r["rx"] + r["tx"] for r in sample))


def discovery(records):
    print("build controller_to_target_ms combined_bytes")
    for version in ("before", "after"):
        endpoints = []
        for guest in (1, 2, 3, 4):
            sample = [r for r in records if r["version"] == version and r["guest"] == guest
                      and r["gateway"] and r["neighbors"] >= max(1, guest - 1)]
            endpoints.append(min(sample, key=lambda r: r["ms"]))
        print(version, [r["ms"] for r in endpoints], sum(r["rx"] + r["tx"] for r in endpoints))


def providers(records):
    print("offering build valid attempted contributing time_ms reader_bytes")
    for count in (1, 2, 3):
        for version in ("before", "after"):
            sample = [r for r in records if r["role"] == "reader" and r["version"] == version
                      and r["offering"] == count]
            ok = [r for r in sample if r["exit"] == 0 and r["contributors"] and r["time_ms"]]
            print(count, version, len(ok), len(sample), [r["contributors"] for r in ok],
                  median(r["time_ms"] for r in ok) if ok else "-",
                  median(r["rx"] + r["tx"] for r in ok) if ok else "-")
    for version in ("before", "after"):
        relays = [r for r in records if r["role"] == "relay" and r["version"] == version]
        print(version, "relay attempts", len(relays), "failed", sum(bool(r["exit"]) for r in relays))


if __name__ == "__main__":
    report(read("ordinary-first.csv"))
    discovery(read("ordinary-discovery.csv"))
    providers(read("provider-selection.csv"))
