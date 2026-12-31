"""Summarize the two-site, staged Global benchmark. Input has numeric events only."""
import argparse
import csv
import re
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ordinary_report import read

ROUTES = {"https": ("torweb", "debian"), "onion": ("onion", "debonion"), "check": ("tor",)}
VERSIONS = ("before", "after")


def capture(folder):
    """Read only numeric QA records from eight bounded serial logs."""
    visits, discovery = [], []
    for version, name in zip(VERSIONS, ("base", "candidate")):
        for guest in (1, 2, 3, 4):
            path = folder / f"guest{guest}" / (name + ".log")
            if path.is_symlink() or not path.is_file():
                raise ValueError("Missing guest log")
            with path.open("rb") as stream:
                data = stream.read(98305)
            if len(data) > 98304:
                raise ValueError("Unexpectedly large guest log")
            trial = 0
            events = None
            for raw in data.splitlines():
                if not re.fullmatch(rb"BTEST [0-9.]+ [a-z0-9-]+(?: -?[0-9]+)+", raw):
                    continue
                _, _, event, *fields = raw.decode("ascii").split()
                values = [int(s) for s in fields]
                if event == "links":
                    neighbors, gateway, ms, rx, tx = values
                    discovery.append(dict(version=version, guest=guest, neighbors=neighbors,
                                          gateway=gateway, ms=ms, rx=rx, tx=tx))
                elif event == "begin" and values[0] == 1:
                    if events is not None:
                        raise ValueError("Incomplete guest round")
                    events, order, peers = {}, [], values[1]
                elif event == "end" and values[0] == 1:
                    if events is None:
                        raise ValueError("Unmatched end of round")
                    for site in ("torweb", "onion", "debian", "debonion", "tor"):
                        valid_page, sandbox, load, commit, *_ = events["page-" + site]
                        loaded, committed, readable, fault, error, progress = events["result-" + site]
                        early_rx, early_tx, rx, tx = events["net-" + site]
                        status, origin_ok, site_title = events["proof-" + site]
                        pending, awaiting, images = events["open-" + site]
                        visits.append(dict(version=version, guest=guest, stage=trial//2 + 1,
                                           round=trial%2 + 1, peers=peers, end_peers=values[2],
                                           site=site, order=order.index(site) + 1, valid=valid_page,
                                           sandbox=sandbox, release_ms=events["lease-" + site][0],
                                           commit_ms=commit, readable_ms=readable, load_ms=load,
                                           read_rx=early_rx, read_tx=early_tx, rx=rx, tx=tx,
                                           loaded=loaded, committed=committed, event=fault,
                                           error=error, progress=progress, exit=values[1],
                                           status=status, origin_ok=origin_ok, site_title=site_title, pending=pending,
                                           awaiting=awaiting, images=images))
                    trial += 1
                    events = None
                elif events is not None and event.startswith(("page-", "net-", "lease-", "result-",
                                                              "proof-", "open-")):
                    if event in events:
                        raise ValueError("Duplicate guest event")
                    if event.startswith("page-"):
                        order.append(event[5:])
                    events[event] = values
            if events is not None:
                raise ValueError("Missing end of round")
    validate(visits)
    return visits, discovery


def accepted(row):
    return (row["sandbox"] and row["committed"] and row["origin_ok"]
            and 200 <= row["status"] < 300 and row["event"] == -1 and row["error"] == -1)


def valid(row):
    return bool(row["valid"] and row["loaded"] and accepted(row))


def readable(row):
    # Some pages are readable long before the last dependent asset.
    return bool(row["site"] != "tor" and row["readable_ms"] > 0 and accepted(row) and
                (valid(row) or (not row["loaded"] and row["site_title"])))


def validate(records):
    for version in VERSIONS:
        for guest in (1, 2):
            for stage in (1, 2, 3):
                for trial in (1, 2):
                    group = [r for r in records if r["version"] == version and r["guest"] == guest
                             and r["stage"] == stage and r["round"] == trial]
                    ordered = sorted(group, key=lambda r: r["order"])
                    expected = ["torweb", "onion", "debian", "debonion"]
                    if (guest + trial - 1) % 2:
                        expected.reverse()
                    if ([r["site"] for r in ordered] != expected + ["tor"] or
                            [r["order"] for r in ordered] != [1, 2, 3, 4, 5]):
                        raise ValueError("Incomplete or duplicate trial")
    if len(records) != 120:
        raise ValueError("Unexpected extra visits")
    for r in records:
        if not (0 <= r["read_rx"] <= r["rx"] and 0 <= r["read_tx"] <= r["tx"]):
            raise ValueError("Nonmonotonic traffic counters")
        if min(r["images"], r["awaiting"]) < 0 or r["awaiting"] + r["images"] > r["pending"]:
            raise ValueError("Inconsistent outstanding resource counts")


def midpoint(samples):
    values = list(samples)
    return median(values) if values else "-"


def comparisons(records, sites):
    """Use all attempts for deadlines and equal sets of visits for byte comparisons."""
    by_key = {}
    for row in records:
        if row["site"] in sites:
            key = row["guest"], row["stage"], row["round"], row["site"]
            by_key.setdefault(key, {})[row["version"]] = row
    matched = [pair for pair in by_key.values() if all(valid(pair[v]) for v in VERSIONS)]
    for version in VERSIONS:
        visits = [pair[version] for pair in by_key.values()]
        settled = [pair[version] for pair in matched]
        yield (version, len(visits),
               sum(readable(r) and r["readable_ms"] <= 5000 for r in visits),
               sum(readable(r) and r["readable_ms"] <= 10000 for r in visits),
               len(settled), sum(r["rx"] + r["tx"] for r in settled),
               midpoint(r["load_ms"] for r in settled))


def paired_stages(records, first_two):
    validate(records)
    return [r for r in records if r["stage"] < 3] if first_two else records


def report(records, *, first_two=False):
    records = paired_stages(records, first_two)
    if first_two:
        print("Comparing only the first two stages of both groups.")
    print("route stage version verified attempts unstable release_ms readable_ms complete_ms early_bytes total_bytes sum_bytes text_count")
    for name, labels in ROUTES.items():
        for stage in (1, 2, 3, "all"):
            if first_two and stage == 3:
                continue
            for version in VERSIONS:
                sample = [r for r in records if r["site"] in labels and r["version"] == version
                          and (stage == "all" or r["stage"] == stage)]
                ok = [r for r in sample if valid(r)]
                visible = [r for r in sample if readable(r)]
                unstable = sum(r["stage"] != r["peers"] or r["stage"] != r["end_peers"] for r in sample)
                print(name, stage, version, len(ok), len(sample), unstable,
                      midpoint(r["release_ms"] for r in ok if r["release_ms"] >= 0),
                      midpoint(r["readable_ms"] for r in visible), midpoint(r["load_ms"] for r in ok),
                      midpoint(r["read_rx"] + r["read_tx"] for r in visible),
                      midpoint(r["rx"] + r["tx"] for r in sample), sum(r["rx"] + r["tx"] for r in sample),
                      len(visible))
    for site in ("torweb", "debian", "onion", "debonion"):
        for version in VERSIONS:
            group = [r for r in records if r["site"] == site and r["version"] == version]
            print(site, version, sum(bool(valid(r)) for r in group),
                  midpoint(r["readable_ms"] for r in group if readable(r)),
                  midpoint(r["load_ms"] for r in group if valid(r)))
    print("route version attempts text_5s text_10s both_complete matched_bytes matched_complete_ms")
    for name in ("https", "onion"):
        for result in comparisons(records, ROUTES[name]):
            print(name, *result)
    def trial_key(r):
        return r["guest"], r["stage"], r["round"]

    unchecked = {trial_key(r) for r in records if r["site"] == "tor" and not valid(r)}
    if unchecked:
        print("Removing the same round from both builds when a Tor check was missing",
              sorted(unchecked))
        for name in ("https", "onion"):
            for version in VERSIONS:
                subset = [r for r in records if trial_key(r) not in unchecked
                          and r["version"] == version and r["site"] in ROUTES[name]]
                print(name, version, len(subset), sum(map(valid, subset)),
                      midpoint(r["readable_ms"] for r in subset if readable(r)),
                      midpoint(r["load_ms"] for r in subset if valid(r)))
    print("Unverified visits (text here can include partial content or errors)")
    for r in records:
        if not valid(r):
            print(r["version"], r["guest"], r["stage"], r["round"], r["site"],
                  r["readable_ms"], r["load_ms"], r["progress"], r["rx"] + r["tx"],
                  int(readable(r)), r["status"], r["pending"], r["awaiting"], r["images"])


def links(records):
    print("build guest gateway_ms first_peer_ms target_ms measured_bytes")
    for version in VERSIONS:
        for guest in (1, 2, 3, 4):
            sample = [r for r in records if r["version"] == version and r["guest"] == guest]
            def at(count):
                return next((r["ms"] for r in sample if r["gateway"] and r["neighbors"] >= count), "-")
            print(version, guest, at(0), at(1), at(max(1, guest-1)), sample[-1]["rx"] + sample[-1]["tx"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, help="Read disposable guest serial logs instead of saved CSVs")
    parser.add_argument("--export", type=Path, help="Write new CSVs in a separate directory")
    parser.add_argument("--first-two", action="store_true",
                        help="Compare stages one and two before the host interruption. Keep all discovery events.")
    args = parser.parse_args()
    if args.export and not args.lab:
        parser.error("--export requires --lab")
    records, changes = (capture(args.lab) if args.lab else
                        (read("route-visits.csv"), read("route-discovery.csv")))
    report(records, first_two=args.first_two)
    links(changes)
    if args.export:
        args.export.mkdir(parents=True, exist_ok=False)
        for name, rows in (("route-visits.csv", records), ("route-discovery.csv", changes)):
            with (args.export / name).open("x", encoding="ascii", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
