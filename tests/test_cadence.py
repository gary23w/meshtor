"""Ensure the slowest full second includes stalls that straddle fixed bins."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cadence import analyse, read, report


class CadenceTest(unittest.TestCase):
    def test_strict_checks_intervals_and_rolling_windows(self):
        self.assertEqual(analyse([8333, 8333, 8334] * 80)["over_budget"], 0)
        self.assertEqual(analyse([8333, 8333, 8334] * 80 + [8335])["over_budget"], 1)
        self.assertTrue(analyse([8333, 8333, 8334] * 80)["strict_pass"])
        self.assertFalse(analyse([8334] * 240)["strict_pass"])
        # A sequence can have exactly 120 completions per rolling second
        # while hiding long waits between alternating fast frames.
        burst = analyse([4000, 13000, 8000] * 80)
        self.assertEqual((burst["average_fps"], burst["rolling_min"]), (120, 120))
        self.assertFalse(burst["strict_pass"])
        self.assertFalse(analyse([5000] * 200 + [5001], 200)["strict_pass"])
        result = analyse([16_666, 16_667, 25_000, 25_001] + [8000] * 125)
        self.assertEqual((result["over_2_periods"], result["over_25_ms"]), (3, 1))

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

    def test_gpu_times_remain_aligned_with_the_draw(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "storm.log"
            csv = Path(directory) / "passes.csv"
            log.write_text("Storm screen GPU ns (-1 unavailable) 9000000 -1 2000000\n"
                           "Frame intervals (us) 15000 20000 970000\n")
            csv.write_text("interval_us,screen_gpu_ns\n15000,9000000\n20000,-1\n970000,2000000\n")
            timing = report(log)
            self.assertEqual(timing, report(csv))
            self.assertFalse(timing["strict_pass"])
            gpu = timing.pop("screen_gpu")
            self.assertEqual(timing, analyse(read(log)))
            self.assertEqual(gpu, dict(samples=2, unavailable=1, median_ns=5500000,
                                       p95_ns=9000000, max_ns=9000000, over_frame_budget=1,
                                       slowest_frame=3, at_slowest_frame_ns=2000000))

    def test_incomplete_and_unavailable_screen_queries(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "storm.log"
            marker = "Storm screen GPU ns (-1 unavailable) "
            frames = "Frame intervals (us) 750000 250000\n"
            for times in ("1", "1 2 3", "0 2", "1 -2", "4294967295 2", "1 2\n" + marker + "1 2"):
                log.write_text(frames + marker + times)
                with self.assertRaises(ValueError):
                    report(log)
            log.write_text(frames + marker + "-1 -1")
            gpu = report(log)["screen_gpu"]
            self.assertEqual(gpu["unavailable"], 2)
            self.assertIsNone(gpu["at_slowest_frame_ns"])
            self.assertIsNone(gpu["max_ns"])
