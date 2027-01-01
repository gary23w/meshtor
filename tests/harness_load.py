"""Run inside a fresh offline UI probe. No model, account or persistent data."""
import argparse
import http.client
import os
from pathlib import Path
import statistics
import subprocess
import time
import zlib


def disposable():
    return (os.getuid() == 1000 and os.environ.get("DISPLAY") == ":0"
            and not Path("/etc/meshtor-installed").exists()
            and "meshtor.private" in Path("/proc/cmdline").read_text().split()
            and Path("/sys/class/dmi/id/product_name").read_text().strip() in ("UI-1", "UI-2")
            and {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})


def find_window(title, pid):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        listing = subprocess.check_output(["wmctrl", "-lp"], text=True, timeout=3)
        for line in listing.splitlines():
            fields = line.split(None, 4)
            if len(fields) == 5 and fields[2] == str(pid):
                # The desktop can relabel Mousepad before the first poll.
                caption = fields[4]
                if title in caption or (title == "Mousepad" and caption.split(" · ")[0] == "Text editor"):
                    return fields[0]
        time.sleep(.1)
    raise RuntimeError("No matching test window for " + title)


def wm(*args):
    subprocess.run(["wmctrl", *args], check=True, timeout=3)


def pressure():
    """Cumulative microseconds with at least one stalled task, where supported."""
    result = {}
    for resource in ("cpu", "memory", "io"):
        try:
            line = Path("/proc/pressure", resource).read_text().splitlines()[0]
            result[resource] = int(line.split("total=")[1])
        except (OSError, IndexError, ValueError):
            pass
    return result


def available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise RuntimeError("Missing memory information")


def main_thread(pid):
    """Linux CPU runtime, runnable delay and major faults of the render thread."""
    task = Path("/proc", str(pid))
    try:
        busy, delay, *_ = map(int, (task / "schedstat").read_text().split())
        # The parenthesized comm field may contain spaces or parentheses.
        stats = (task / "stat").read_text().rsplit(")", 1)[1].split()
        return busy, delay, int(stats[9])
    except (OSError, ValueError, IndexError):
        return None


def reference_cost(pattern):
    """CPU µs for two fixed workloads independent of X, GL and network I/O."""
    start = time.thread_time_ns()
    zlib.crc32(pattern)
    middle = time.thread_time_ns()
    sum(range(16000))
    end = time.thread_time_ns()
    return (middle - start) // 1000, (end - middle) // 1000


def sample_interval(pattern, samples, begin, hz):
    """Use the existing half-second health-check pause. Never catch up in a burst."""
    if pattern is None:
        time.sleep(.5)
        return
    deadline = time.monotonic() + .5
    for _ in range(hz // 2):
        now = time.monotonic()
        if now >= deadline:
            break
        samples.append((round(now - begin, 4), *reference_cost(pattern)))
        delay = min(1 / hz, deadline - time.monotonic())
        if delay <= 0:
            break
        time.sleep(delay)


def split_cores(command, available):
    """Isolate the two interactively measured applications on a four-vCPU guest."""
    cpus = sorted(available)
    if len(cpus) != 4:
        raise ValueError("--split-cores requires four available guest CPUs")
    if command == "rain":
        return cpus[3:]
    if command == "garrett":
        return cpus[2:3]
    return cpus[:2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--disposable", required=True, action="store_true")
    parser.add_argument("--target", type=int, choices=(120, 200), default=120)
    parser.add_argument("--apps", action="store_true",
                        help="also keep an offline Web window and a blank editor open")
    parser.add_argument("--settings", action="store_true",
                        help="raise Home for the host --settings probe instead of typing in Terminal")
    parser.add_argument("--mixed", action="store_true",
                        help="switch from Terminal to Home after 37 seconds for the mixed host probe")
    parser.add_argument("--timings", action="store_true", help="include all Rain frame times")
    parser.add_argument("--gpu-time", action="store_true", help="include diagnostic Storm screen GPU times")
    parser.add_argument("--split-cores", action="store_true",
                        help="keep Garrett and the scene on distinct guest CPUs, other apps on the first two")
    parser.add_argument("--cpu-reference", action="store_true",
                        help="time a small fixed CPU workload at each health check")
    parser.add_argument("--cpu-hz", type=int, choices=(2, 4, 8, 16), default=2,
                        help="fixed work samples per second with --cpu-reference")
    scenes = parser.add_mutually_exclusive_group()
    scenes.add_argument("--meridian", action="store_true", help="replace Rain with the Meridian 3D chase")
    scenes.add_argument("--storm", action="store_true", help="run Meridian Storm, including CPU weather")
    parser.add_argument("--scale", type=int, choices=(50, 75, 100, 150, 200), default=100)
    args = parser.parse_args()
    if args.gpu_time and not (args.storm and args.timings):
        parser.error("--gpu-time requires --storm --timings")
    if args.settings and args.mixed:
        parser.error("Choose either --settings or --mixed")
    if args.cpu_hz != 2 and not args.cpu_reference:
        parser.error("--cpu-hz requires --cpu-reference")
    if not (args.meridian or args.storm) and args.scale != 100:
        parser.error("--scale requires --meridian or --storm")
    if not disposable():
        raise SystemExit("Requires a diskless offline UI test guest")
    started = []

    def app(*command):
        if args.split_cores:
            # Start with the intended mask so child threads inherit it.
            # Restore the probe even if spawning the application fails.
            previous = os.sched_getaffinity(0)
            cpus = split_cores(command[0], previous)
            try:
                os.sched_setaffinity(0, cpus)
                process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
            finally:
                os.sched_setaffinity(0, previous)
            print("Assigned", command[0], cpus, flush=True)
        else:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
        started.append(process)
        return process

    try:
        if args.apps:
            web = app("web")
            find_window("Web", web.pid)
            editor = app("mousepad", "--disable-server")
            find_window("Mousepad", editor.pid)
            print("Background apps ready: Web and Mousepad", flush=True)
        harness = app("garrett", "--local")
        desk = find_window("Agent Garrett", harness.pid)
        time.sleep(1.3)
        wm("-ir", desk, "-b", "remove,maximized_vert,maximized_horz")
        wm("-ir", desk, "-e", "0,350,0,920,740")
        terminal = app("xfce4-terminal", "--disable-server", "--title=LoadTest",
                       "--geometry=54x10+640+285", "--execute", "/bin/cat")
        term = find_window("LoadTest", terminal.pid)
        wm("-ir", term, "-e", "0,639,284,530,220")
        scene = "--storm" if args.storm else "--meridian" if args.meridian else None
        rain = app("rain", "--minute", "--once", "--target", str(args.target),
                   *([scene, "--scale", str(args.scale)] if scene else []),
                   *(["--timings"] if args.timings else []),
                   *(["--gpu-time"] if args.gpu_time else []))
        find_window("Meridian" if scene else "Rain", rain.pid)
        wm("-ia", desk)
        wm("-ia", term)
        if args.settings:
            subprocess.run(["mesh-home", "--toggle"], check=True, timeout=3)
        time.sleep(1.5)
        print("HARNESS READY", args.target, time.monotonic_ns() // 1000, flush=True)
        references = []
        pattern = bytes(range(256))*1024 if args.cpu_reference else None
        initial = pressure()
        raw_clock = getattr(time, "CLOCK_MONOTONIC_RAW", None)
        if args.timings and raw_clock is not None:
            raw_start = time.clock_gettime(raw_clock)
        begin = time.monotonic()
        minimum = available()
        times, missed = [], 0
        previous = initial
        last_poll = begin
        peaks = {}
        last_task = main_thread(rain.pid) if args.timings else None
        thread_windows = []
        switched = False
        while rain.poll() is None:
            if args.mixed and not switched and time.monotonic() - begin >= 37:
                # The Start panel is hidden on a fresh session.
                subprocess.run(["mesh-home", "--toggle"], check=True, timeout=3)
                print("SETTINGS READY", flush=True)
                switched = True
            if any(process.poll() is not None for process in started if process is not rain):
                raise RuntimeError("Workload ended early")
            minimum = min(minimum, available())
            if args.timings:
                # Retain peak PSI windows in memory until rendering stops.
                # Timestamp at the midpoint rather than assigning an entire
                # 0.5 s interval to the time of a single stall.
                snapshot, now = pressure(), time.monotonic()
                task = main_thread(rain.pid)
                if last_task and task and now - last_poll >= .1:
                    thread_windows.append((round((now + last_poll)/2 - begin, 3),
                                           round(1000*(now - last_poll), 2),
                                           round((task[0] - last_task[0])/1e6, 2),
                                           round((task[1] - last_task[1])/1e6, 2),
                                           task[2] - last_task[2]))
                last_task = task
                for name, value in snapshot.items():
                    if name in previous:
                        delta = (value - previous[name]) / 1000
                        if delta > peaks.get(name, (0,))[0]:
                            peaks[name] = (round(delta, 2), round((now+last_poll)/2-begin, 2),
                                           round(now-last_poll, 3))
                previous, last_poll = snapshot, now
            before = time.monotonic()
            conn = http.client.HTTPConnection("127.0.0.1", 8787, timeout=1.5)
            try:
                conn.request("GET", "/api/v1/health")
                reply = conn.getresponse()
                reply.read()
                if reply.status == 200:
                    times.append(1000 * (time.monotonic() - before))
                else:
                    missed += 1
            except (OSError, http.client.HTTPException):
                missed += 1
            finally:
                conn.close()
            sample_interval(pattern, references, begin, args.cpu_hz)
        elapsed = time.monotonic() - begin
        if references:
            print("CPU reference (elapsed s, crc32 us, sum us)", *references, flush=True)
        if args.timings:
            print("Peak guest pressure windows (ms, midpoint s, length s)", peaks, flush=True)
            if thread_windows:
                print("Renderer windows (midpoint s, length ms, main CPU ms, runnable ms, major faults)",
                      *thread_windows, flush=True)
        if args.timings and raw_clock is not None:
            raw_elapsed = time.clock_gettime(raw_clock) - raw_start
            print("Workload elapsed s", "monotonic", round(elapsed, 4),
                  "raw", round(raw_elapsed, 4), flush=True)
        busy = {name: round((value - initial[name]) / (elapsed * 10000), 2)
                for name, value in pressure().items() if name in initial}
        print("Guest minimum available MiB", minimum, "pressure %", busy, flush=True)
        print("Local health checks", len(times), "misses", missed, "median ms",
              round(statistics.median(times), 2) if times else None,
              "worst ms", round(max(times, default=0), 2), flush=True)
        return rain.returncode if times and not missed else 2
    finally:
        for process in reversed(started):
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
