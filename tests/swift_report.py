"""Check and summarize the disposable live-Tor page samples, including failures."""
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


def report():
    with (Path(__file__).resolve().parents[1] / "docs/swift-web.csv").open(newline="") as file:
        data = list(csv.DictReader(file))
    attempts = Counter((r["stage"], r["round"], r["guest"], r["site"]) for r in data)
    expected = Counter((stage, pair, guest, site) for stage in ("before", "initial", "after")
                       for pair in ("1", "2") for guest in ("1", "2") for site in PAGES + ("tor",))
    assert attempts == expected, "Incomplete or duplicated test pair"
    for r in data:
        assert r["peers"] == r["guard"] == "1"
        if r["ready_ms"]:
            assert int(r["ready_ms"]) >= int(r["commit_ms"])
            assert int(r["rx_ready"]) <= int(r["rx"]) and int(r["tx_ready"]) <= int(r["tx"])
        if r["ok"] == "1":
            assert r["webkit_done"] == "1" and not r["error_code"]
            if r["site"] in DUCK:
                assert r["ready_ms"]
    for stage in ("before", "initial", "after"):
        samples = [r for r in data if r["stage"] == stage]
        checks = [r for r in samples if r["site"] == "tor"]
        print(stage, "positive Tor checks", sum(int(r["ok"]) for r in checks), "of", len(checks))
        print("group visits ready complete median_ready_ms median_complete_ms median_bytes_ready rx tx bytes")
        groups = {"all": PAGES, "https": WEB, "onions": ONION + DUCK, "mirrors": ONION,
                  "ddg": DUCK, **{k: (k,) for k in PAGES}}
        for name, sites in groups.items():
            rows = [r for r in samples if r["site"] in sites]
            done = [r for r in rows if r["ok"] == "1"]
            rx = sum(int(r["rx"]) for r in rows)
            tx = sum(int(r["tx"]) for r in rows)
            print(name, len(rows), sum(bool(r["ready_ms"]) for r in rows), len(done),
                  middle(rows, "ready_ms"), middle(done, "elapsed_ms"), middle(rows, "rx_ready", "tx_ready"),
                  rx, tx, rx + tx)


if __name__ == "__main__":
    report()
