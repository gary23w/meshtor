"""Test-only guest probe. The shipped rootfs must never contain this file."""
import os
from pathlib import Path
import re
import socket
import sys
import time


def report(what, n=0):
    now = time.clock_gettime(time.CLOCK_BOOTTIME)
    print(f"MTQA {now:.2f} {what} {n}", flush=True)


def observe():
    report("boot")
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as desk:
                desk.connect("/run/meshtor/control")
                desk.sendall(b"DESK\n")
                last = -1
                received = set()
                with desk.makefile("rb") as lines:
                    for line in lines:
                        fields = line.rstrip(b"\n").split(b"\t")
                        if fields[0] == b"READY":
                            report("ready")
                        elif fields[0] == b"PEERS":
                            n = len(fields[1].split())
                            if n != last:
                                report("peers", n)
                                last = n
                                if n:
                                    desk.sendall(b"1\t*\tmesh-trial\n")
                        elif fields[0] == b"IN" and fields[3:] == [b"mesh-trial"]:
                            received.add(fields[1])
                            report("received", len(received))
            report("reset")
        except OSError:
            pass
        time.sleep(.25)


if __name__ == "__main__":
    lab = next((a[6:] for a in Path("/proc/cmdline").read_text().split()
                if a.startswith("mtlab=")), "")
    if not re.fullmatch("[0-9a-f]{32}", lab) or lab == "0" * 32:
        raise SystemExit("Missing isolated test network")
    if sys.argv[1:] == ["launch"]:
        os.environ.update(MT_LAB=lab, MT_OFFSET="19150")
        os.execl("/usr/local/lib/meshtor/live", "live")
    elif sys.argv[1:] == ["observe"]:
        observe()
