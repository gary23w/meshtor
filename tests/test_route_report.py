"""Exercise the serial collection and scoring without a browser or network."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from route_report import ROUTES, capture, comparisons, paired_stages, readable, valid, validate


class RouteReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for guest in range(1, 5):
            home = self.folder / f"guest{guest}"
            home.mkdir()
            records = ["links 0 1 10 2 1", f"links {max(1, guest-1)} 1 30 36 22"]
            if guest <= 2:
                for i in range(6):
                    stage = i // 2 + 1
                    route = ["torweb", "onion", "debian", "debonion"]
                    if (guest + i) % 2:
                        route.reverse()
                    records.append(f"begin 1 {stage}")
                    for site in route + ["tor"]:
                        records.extend([
                            f"proof-{site} 200 1 1", f"page-{site} 1 1 500 200 10 20",
                            f"lease-{site} 160", f"open-{site} 0 0 0",
                            f"result-{site} 1 1 295 -1 -1 100", f"net-{site} 450 228 900 456",
                        ])
                    records.append(f"end 1 0 {stage}")
            for name in ("base", "candidate"):
                with (home / (name + ".log")).open("wb") as out:
                    out.write(b"ignored diagnostics\r\nBTEST 0 links nonnumeric\r\n")
                    out.writelines(f"BTEST 1.5 {row}\r\n".encode("ascii") for row in records)

    def test_round_trip(self):
        rows, discovery = capture(self.folder)
        self.assertEqual((len(rows), len(discovery)), (120, 16))
        self.assertTrue(all(valid(row) for row in rows))
        self.assertEqual(sum(map(readable, rows)), 96)
        self.assertEqual({row["order"] for row in rows if row["site"] == "tor"}, {5})
        self.assertNotIn("diagnostics", repr(rows + discovery))

    def test_partial_text_needs_an_expected_response(self):
        rows, _ = capture(self.folder)
        row = dict(rows[0], loaded=0, valid=0, pending=1, awaiting=1, progress=93)
        self.assertTrue(readable(row))
        self.assertFalse(valid(row))
        for change in (dict(status=403), dict(status=500), dict(origin_ok=0), dict(committed=0),
                       dict(site_title=0), dict(sandbox=0), dict(error=24), dict(event=1),
                       dict(loaded=1), dict(readable_ms=-1), dict(site="tor")):
            self.assertFalse(readable(dict(row, **change)), change)
        for change in (dict(status=403), dict(origin_ok=0), dict(sandbox=0), dict(error=1)):
            self.assertFalse(valid(dict(rows[0], **change)), change)

    def test_deadlines_keep_failures_but_matched_bytes_drop_both_halves(self):
        rows, _ = capture(self.folder)
        first = next(r for r in rows if r["site"] == "onion")
        first.update(loaded=0, valid=0, readable_ms=8900, rx=3000)
        before, after = comparisons(rows, ROUTES["onion"])
        self.assertEqual(before, ("before", 24, 23, 24, 23, 23 * 1356, 500))
        self.assertEqual(after, ("after", 24, 24, 24, 23, 23 * 1356, 500))
        first.update(status=503)
        self.assertEqual(next(comparisons(rows, ROUTES["onion"]))[2:4], (23, 23))

    def test_capture_rejects_missing_repeated_or_misordered_data(self):
        rows, _ = capture(self.folder)
        for change in (dict(read_tx=800), dict(images=3), dict(site="tor"), dict(order=2)):
            with self.assertRaises(ValueError):
                validate([dict(rows[0], **change), *rows[1:]])
        with self.assertRaises(ValueError):
            validate(rows[1:])
        path = self.folder / "guest1/base.log"
        path.write_bytes(path.read_bytes().replace(b"BTEST 1.5 begin 1 1",
                         b"BTEST 1.5 begin 1 1\nBTEST 2 lease-onion 500", 1))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            capture(self.folder)

    def test_first_two_comparison_still_checks_all_input(self):
        rows, _ = capture(self.folder)
        self.assertEqual(paired_stages(rows, False), rows)
        paired = paired_stages(rows, True)
        self.assertEqual(len(paired), 80)
        self.assertEqual({r["stage"] for r in paired}, {1, 2})
        with self.assertRaises(ValueError):
            paired_stages(rows[:-1], True)


if __name__ == "__main__":
    unittest.main()
