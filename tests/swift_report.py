"""Check and summarize the disposable live-Tor page samples, including failures."""
import argparse
from collections import Counter
import csv
from pathlib import Path
from statistics import median

WEB = ("debian", "torweb")
ONION = ("debonion", "onion")
DUCK = ("duck", "search")
PAGES = WEB + ONION + DUCK


def middle(rows, *keys):
    values = [sum(int(r[k]) for k in keys) for r in rows if all(r[k] for k in keys)]
    return median(values) if values else "-"


def display_report(path):
    with path.open(newline="") as file:
        events = list(csv.DictReader(file))
    metrics = {"navigate": 12, "launcher": 16, "address": 16, "terminal": 16}
    actual = Counter((e["build"], e["display"], e["task"], int(e["event"])) for e in events)
    builds = ("before", "intermediate", "after")
    drivers = ("2d", "virgl")
    expected = Counter((build, driver, task, index) for build in builds for driver in drivers
                       for task, count in metrics.items() for index in range(1, count + 1))
    assert actual == expected, "Incomplete or duplicated display test"
    print("build display task events misses median_ms worst_ms")
    for build in builds:
        for driver in drivers:
            for task, count in metrics.items():
                values = [float(e["ms"]) for e in events if e["build"] == build and
                          e["display"] == driver and e["task"] == task and e["ms"]]
                assert all(0 < v <= 1250 for v in values)
                print(build, driver, task, count, count - len(values),
                      round(median(values), 2) if values else "-", max(values, default="-"))


def report(edge=False):
    stages = ("before", "after") if edge else ("before", "initial", "after")
    name = "edge-web.csv" if edge else "swift-web.csv"
    with (Path(__file__).resolve().parents[1] / "docs" / name).open(newline="") as file:
        data = list(csv.DictReader(file))
    attempts = Counter((r["stage"], r["round"], r["guest"], r["site"]) for r in data)
    rounds = {stage: ("1", "2") for stage in stages}
    if edge:
        rounds["after"] = ("1", "2", "3")
    expected = Counter((stage, pair, guest, site) for stage in stages
                       for pair in rounds[stage] for guest in ("1", "2") for site in PAGES + ("tor",))
    assert attempts == expected, "Incomplete or duplicated test pair"
    for r in data:
        assert r["guard"] == "1"
        if edge and r["stage"] == "after":
            assert r["peers"] in ("0", "1")
        else:
            assert r["peers"] == "1"
        if r["ready_ms"]:
            assert int(r["ready_ms"]) >= int(r["commit_ms"])
            assert int(r["rx_ready"]) <= int(r["rx"]) and int(r["tx_ready"]) <= int(r["tx"])
        if r["ok"] == "1":
            assert r["webkit_done"] == "1" and not r["error_code"]
            if r["site"] in DUCK:
                assert r["ready_ms"]
    cohorts = {stage: [r for r in data if r["stage"] == stage] for stage in stages}
    if edge:
        # Retain every visit. Report the scheduled comparison and a separate
        # same-peer comparison to make a missed peer rendezvous explicit.
        cohorts["first-four"] = [r for r in cohorts["after"] if r["round"] in ("1", "2")]
        cohorts["one-peer"] = [r for r in cohorts["after"] if r["peers"] == "1"]
        cohorts["no-peer"] = [r for r in cohorts["after"] if r["peers"] == "0"]
    for stage, samples in cohorts.items():
        if edge:
            print(stage, "peer counts per visit", dict(Counter(r["peers"] for r in samples if r["site"] != "tor")))
        checks = [r for r in samples if r["site"] == "tor"]
        print(stage, "positive Tor checks", sum(int(r["ok"]) for r in checks), "of", len(checks))
        print("group visits ready complete median_ready_ms median_complete_ms median_bytes_ready rx tx bytes")
        groups = {"all": PAGES, "https": WEB, "onions": ONION + DUCK, "mirrors": ONION,
                  "ddg": DUCK, **{k: (k,) for k in PAGES}}
        if edge:
            groups["first-https"] = WEB
        for name, sites in groups.items():
            rows = [r for r in samples if r["site"] in sites]
            if name == "first-https":
                # Meter guest two reverses the sequence and opens a mirror first.
                rows = [r for r in rows if r["site"] == WEB[int(r["guest"]) - 1]]
            done = [r for r in rows if r["ok"] == "1"]
            rx = sum(int(r["rx"]) for r in rows)
            tx = sum(int(r["tx"]) for r in rows)
            print(name, len(rows), sum(bool(r["ready_ms"]) for r in rows), len(done),
                  middle(rows, "ready_ms"), middle(done, "elapsed_ms"), middle(rows, "rx_ready", "tx_ready"),
                  rx, tx, rx + tx)
    if edge:
        display_report(Path(__file__).resolve().parents[1] / "docs/edge-input.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", action="store_true", help="Report the Swift to Edge comparison")
    report(parser.parse_args().edge)
