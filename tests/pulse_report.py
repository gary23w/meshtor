"""Recompute browser and network totals from numeric disposable VM output."""
import csv
from pathlib import Path
from statistics import median

DOCS = Path(__file__).resolve().parents[1] / "docs"


def read(name):
    with (DOCS / name).open(newline="") as stream:
        return list(csv.DictReader(stream))


def value(rows, *keys):
    return median(sum(int(row[k]) for k in keys) for row in rows) if rows else "-"


def report():
    pages = read("pulse-web.csv")
    for stage in ("before", "interim", "after"):
        data = [r for r in pages if r["stage"] == stage]
        assert len(data) == 25
        assert all(r["guard"] == "1" and r["peers"] == r["observed"] for r in data)
        for row in data:
            assert (row["visible"] != "") == (row["rxAtText"] != "" and row["txAtText"] != "")
            if row["visible"]:
                assert int(row["visible"]) >= int(row["commit"])
                assert int(row["rxAtText"]) <= int(row["rx"]) and int(row["txAtText"]) <= int(row["tx"])
        checks = [r for r in data if r["site"] == "tor"]
        print(stage, "Tor check", sum(int(r["ok"]) for r in checks), "of", len(checks))
        print("target attempts text complete text_ms full_ms bytes_to_text bytes_to_full rx tx")
        for label in ("https", "onions", "debian", "torweb", "onion", "debonion", "1", "2", "all"):
            rows = [r for r in data if r["site"] != "tor" and label in
                    (r["site"], r["observed"], "onions" if "onion" in r["site"] else "https", "all")]
            visible = [r for r in rows if r["visible"]]
            ok = [r for r in rows if r["ok"] == "1"]
            print(label, len(rows), len(visible), len(ok), value(visible, "visible"), value(ok, "elapsed"),
                  value(visible, "rxAtText", "txAtText"), value(ok, "rx", "tx"),
                  sum(int(r["rx"]) for r in rows), sum(int(r["tx"]) for r in rows))
    samples = read("pulse-input.csv")
    for stage in ("before", "after", "idle"):
        for control in ("search", "terminal", "address", "click"):
            values = [int(r["ms"]) for r in samples if (r["stage"], r["control"]) == (stage, control)]
            print(stage, control, len(values), "median ms", median(values), "maximum ms", max(values))
    for row in read("pulse-discovery.csv"):
        print(row["stage"], row["mode"], row["guest"], row["first"], row["all"], row["end"])


if __name__ == "__main__":
    report()
