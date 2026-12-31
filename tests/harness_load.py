"""Run inside a fresh offline UI probe. No model, account or persistent data."""
import argparse
import http.client
import os
from pathlib import Path
import statistics
import subprocess
import time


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
            if len(fields) == 5 and fields[2] == str(pid) and title in fields[4]:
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--disposable", required=True, action="store_true")
    parser.add_argument("--target", type=int, choices=(120, 200), default=120)
    parser.add_argument("--apps", action="store_true",
                        help="also keep an offline Web window and a blank editor open")
    args = parser.parse_args()
    if not disposable():
        raise SystemExit("Requires a diskless offline UI test guest")
    started = []

    def app(*command):
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
        started.append(process)
        return process

    try:
        if args.apps:
            web = app("web")
            find_window("MeshTor Web", web.pid)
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
        rain = app("rain", "--minute", "--once", "--target", str(args.target))
        find_window("Digital rain", rain.pid)
        wm("-ia", desk)
        wm("-ia", term)
        time.sleep(1.5)
        print("HARNESS READY", args.target, flush=True)
        initial = pressure()
        begin = time.monotonic()
        minimum = available()
        times, missed = [], 0
        while rain.poll() is None:
            if any(process.poll() is not None for process in started if process is not rain):
                raise RuntimeError("Workload ended early")
            minimum = min(minimum, available())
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
            time.sleep(.5)
        elapsed = time.monotonic() - begin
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
