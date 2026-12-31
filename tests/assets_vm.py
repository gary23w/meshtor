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
    index = int(re.fullmatch(r"MTScale([1-3])", Path("/sys/class/dmi/id/product_name").read_text().strip())[1])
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
        if link[1] and peers >= 2:
            break
        time.sleep(.2)

    fd = os.open("/dev/ttyS2", os.O_RDWR | os.O_NOCTTY)
    tty.setraw(fd)
    report("ready", index)
    while True:
        digit = os.read(fd, 1)
        if digit == b"9":
            return 0
        if digit not in (b"0", b"1", b"2", b"3", b"4", b"5", b"6", b"7", b"8"):
            continue
        op = int(digit)
        report("begin", op, meter.read().get("peers", -1))
        if op in (1, 8):
            args = ["web_launch.py", "--disposable", "--quick", "--meter", "--global-scale"]
            if (index == 2) != (op == 8):
                args.append("--reverse")
        else:
            args = ["assets_visit.py", "--disposable", str(op)]
        try:
            with subprocess.Popen([sys.executable, "-I", "-B", *args], cwd=HERE,
                                  stdout=subprocess.PIPE, text=True) as proc:
                for line in proc.stdout:
                    if re.fullmatch(r"BTEST [0-9.]+ [a-z0-9-]+( [-0-9.]+)+", line.strip()):
                        print(line.strip(), flush=True)
                status = proc.wait()
        except OSError:
            status = 99
        report("end", op, status, meter.read().get("peers", -1))


if __name__ == "__main__":
    raise SystemExit(main())
