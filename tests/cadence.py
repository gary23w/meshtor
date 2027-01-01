"""Measure frame pacing from one Rain --timings log or interval CSV per run."""
import argparse
from bisect import bisect_right
import csv
from itertools import accumulate
import json
from math import ceil
from pathlib import Path
from statistics import median


SECOND = 1_000_000
MARKER = "Frame intervals (us) "
GPU_MARKER = "Storm screen GPU ns (-1 unavailable) "


def read_trace(path):
    with path.open(encoding="utf-8", newline="") as source:
        if path.suffix == ".csv":
            rows = csv.DictReader(source)
            if "interval_us" not in (rows.fieldnames or ()):
                raise ValueError("Expected a CSV with interval_us")
            frames = []
            gpu = [] if "screen_gpu_ns" in rows.fieldnames else None
            for row in rows:
                frames.append(int(row["interval_us"]))
                if gpu is not None:
                    gpu.append(int(row["screen_gpu_ns"] or ""))
            return frames, gpu
        runs, timers = [], []
        for line in source:
            if MARKER in line:
                runs.append(line.partition(MARKER)[2])
            if GPU_MARKER in line:
                timers.append(line.partition(GPU_MARKER)[2])
        if len(runs) != 1 or len(timers) > 1:
            raise ValueError("Supply one complete --timings run per file")
        return list(map(int, runs[0].split())), list(map(int, timers[0].split())) if timers else None


def read(path):
    return read_trace(path)[0]


def report(path, hz=120):
    frames, gpu = read_trace(path)
    result = analyse(frames, hz)
    if gpu is None:
        return result
    # Keep the query in the slot of the draw it measured, including holes.
    # Elapsed GPU time covers only the screen pass. It cannot be subtracted
    # from a swap interval to estimate CPU time when the two overlap.
    if len(gpu) != len(frames) or any(n != -1 and not 0 < n < 0xffffffff for n in gpu):
        raise ValueError("Expected one screen time or -1 for every measured frame")
    valid = sorted(n for n in gpu if n > 0)
    slow = frames.index(max(frames))
    result["screen_gpu"] = {
        "samples": len(valid),
        "unavailable": len(gpu) - len(valid),
        "median_ns": median(valid) if valid else None,
        "p95_ns": valid[ceil(.95 * len(valid)) - 1] if valid else None,
        "max_ns": valid[-1] if valid else None,
        "over_frame_budget": sum(n * hz > 1_000_000_000 for n in valid),
        "slowest_frame": slow + 1,
        "at_slowest_frame_ns": gpu[slow] if gpu[slow] > 0 else None,
    }
    return result


def analyse(intervals, hz=120):
    if not intervals or min(intervals) <= 0 or hz <= 0:
        raise ValueError("Expected positive frame intervals and target rate")
    ends = list(accumulate(intervals, initial=0))
    duration = ends[-1]
    if duration < SECOND:
        raise ValueError("Need at least one full second")

    def count(start):
        # Count completions in (start, start + 1 s]. An interval crossing
        # the right edge counts when the frame actually finishes.
        return bisect_right(ends, start + SECOND) - bisect_right(ends, start)

    # Moving the window can only lower the count when the left edge
    # excludes a completion. Include time zero for a slow first frame.
    fewest, start = min((count(t), t) for t in ends if t + SECOND <= duration)
    aligned = [count(t) for t in range(0, duration - SECOND + 1, SECOND)]
    ordered = sorted(intervals)
    n = len(ordered)
    return {
        "frames": n,
        "elapsed_us": duration,
        "average_fps": round(n * SECOND / duration, 3),
        "target_hz": hz,
        "p95_ms": ordered[ceil(.95 * n) - 1] / 1000,
        "p99_ms": ordered[ceil(.99 * n) - 1] / 1000,
        "max_ms": ordered[-1] / 1000,
        "max_end_us": ends[intervals.index(ordered[-1]) + 1],
        "over_budget": sum(us > ceil(SECOND / hz) for us in intervals),
        "over_1_5_periods": sum(2 * us * hz > 3 * SECOND for us in intervals),
        "over_2_periods": sum(us * hz > 2 * SECOND for us in intervals),
        "over_25_ms": sum(us > 25_000 for us in intervals),
        "aligned_median": median(aligned),
        "aligned_min": min(aligned),
        "seconds_at_target": sum(count >= hz for count in aligned),
        "full_seconds": len(aligned),
        "rolling_min": fewest,
        "rolling_start_us": start,
        # The log rounds intervals to whole microseconds. An ideal 120 Hz
        # stream has both 8333 and 8334 samples. Keep the last partial second.
        "strict_pass": fewest >= hz and ordered[-1] <= ceil(SECOND / hz),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, nargs="+")
    parser.add_argument("--hz", type=int, default=120, choices=(120, 200))
    parser.add_argument("--strict", action="store_true",
                        help="Require every rolling second and each measured frame to meet the target")
    args = parser.parse_args()
    reports = {str(p): report(p, args.hz) for p in args.log}
    print(json.dumps(reports, indent=2))
    if args.strict and not all(r["strict_pass"] for r in reports.values()):
        raise SystemExit(1)
