"""Fixed commands and aggregate measurements for disposable asset QA guests."""
from pathlib import Path
import os
import re
import subprocess
import sys
import time
import tty

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, "/usr/local/lib/meshtor")


def report(*args):
    print("BTEST 0", *args, flush=True)


def main():
    from global_vm import traffic
    from workbench import Indicator

    if ("--disposable" not in sys.argv or Path("/etc/meshtor-installed").exists() or
            "meshtor.discoverytest" not in Path("/proc/cmdline").read_text().split() or
            "MT_LAB=scale-" not in Path("/etc/systemd/system/meshtor.service.d/qa.conf").read_text()):
        raise SystemExit(1)
    index = int(re.fullmatch(r"MTScale([1-4])", Path("/sys/class/dmi/id/product_name").read_text().strip())[1])
    # In the side-by-side test the first two readers start alone. Each
    # additional guest reports ready after joining the earlier guests.
    target = max(1, index-1) if "--staged" in sys.argv else 3
    meter = Indicator()
    start, before, last = time.monotonic(), traffic(), None
    while time.monotonic() - start < 205:
        state = meter.read()
        peers = state.get("peers", -1)
        link = peers, int(bool(state.get("web")))
        if link != last:
            last = link
            report("links", *link, round((time.monotonic()-start)*1000),
                   *(a - b for a, b in zip(traffic(), before)))
        if link[1] and peers >= target:
            break
        time.sleep(.2)

    fd = os.open("/dev/ttyS2", os.O_RDWR | os.O_NOCTTY)
    tty.setraw(fd)
    report("ready", index)
    rounds = 0
    while True:
        digit = os.read(fd, 1)
        if digit == b"9":
            return 0
        if digit not in (b"0", b"1", b"2", b"3", b"4", b"5", b"6", b"7", b"8", b"f"):
            continue
        op = 10 if digit == b"f" else int(digit)
        report("begin", op, meter.read().get("peers", -1))
        if op == 1:
            # Fresh process, browser context and first submitted route for each target.
            order = ["torweb", "onion"]
            diverse = "--two-sites" in sys.argv
            if diverse:
                order.extend(("debian", "debonion"))
            if (rounds + index) % 2:
                order.reverse()
            rounds += 1
            jobs = [["web_launch.py", "--disposable", "--quick", "--meter", "--global-scale",
                     "--first-" + target] + (["--two-sites"] if diverse else [])
                    for target in [*order, "tor"]]
        elif "--built-pack" in sys.argv or "--source-images" in sys.argv:
            if op not in (4, 5, 6, 7):
                return 1
            mode = "--built-pack" if "--built-pack" in sys.argv else "--source-images"
            jobs = [["assets_visit.py", "--disposable", str(op), mode]]
        else:
            jobs = [["assets_visit.py", "--disposable", str(op), "--speed"]]
        status = 0
        for args in jobs:
            try:
                with subprocess.Popen([sys.executable, "-I", "-B", *args], cwd=HERE,
                                      stdout=subprocess.PIPE, text=True) as proc:
                    for line in proc.stdout:
                        if re.fullmatch(r"BTEST [0-9.]+ [a-z0-9-]+( [-0-9.]+)+", line.strip()):
                            print(line.strip(), flush=True)
                    status |= proc.wait()
            except OSError:
                status = 99
        report("end", op, status, meter.read().get("peers", -1))


if __name__ == "__main__":
    raise SystemExit(main())
