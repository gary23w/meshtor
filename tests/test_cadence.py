"""Ensure the slowest full second includes stalls that straddle fixed bins."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cadence import analyse, read


class CadenceTest(unittest.TestCase):
    def test_regular_swaps_and_partial_tail(self):
        result = analyse([5000] * 401, 200)
        self.assertEqual(result["average_fps"], 200)
        self.assertEqual(result["full_seconds"], 2)
        self.assertEqual(result["seconds_at_target"], 2)
        self.assertEqual(result["rolling_min"], 200)
        self.assertEqual(result["frames"], 401)

    def test_pause_across_second_boundary(self):
        result = analyse([5000] * 100 + [1_100_000] + [5000] * 100, 200)
        self.assertEqual(result["rolling_min"], 0)
        self.assertEqual(result["rolling_start_us"], 500_000)
        self.assertEqual(result["aligned_min"], 81)
        self.assertEqual(result["max_ms"], 1100)
        self.assertEqual(result["max_end_us"], 1_600_000)

    def test_initial_stall_and_exact_threshold(self):
        self.assertEqual(analyse([1_100_000, 1000])["rolling_min"], 0)
        result = analyse([12500, 12501] + [8000] * 125)
        self.assertEqual(result["over_1_5_periods"], 1)

    def test_malformed_intervals(self):
        for times in ([], [0, 1_000_000], [999_999], [1_000_000, -1]):
            with self.assertRaises(ValueError):
                analyse(times)

    def test_log_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "rain.log"
            csv = Path(directory) / "timing.csv"
            line = "Frame intervals (us) 8300 8400\n"
            log.write_text("Ready\n" + line)
            csv.write_text("frame,interval_us\n1,8300\n2,8400\n")
            self.assertEqual(read(log), [8300, 8400])
            self.assertEqual(read(csv), read(log))
            log.write_text(line * 2)
            with self.assertRaises(ValueError):
                read(log)
            csv.write_text("frame,elapsed_us\n1,123\n")
            with self.assertRaises(ValueError):
                read(csv)
