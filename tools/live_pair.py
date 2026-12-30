#!/usr/bin/env python3
"""Start one or two diskless QEMU desktops on their native X display."""
import argparse
from contextlib import contextmanager
import hashlib
import ctypes as c
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


@contextmanager
def boot_media(iso, *, stage=None):
    """On WSL, replace repeated DrvFs reads with one verified local copy."""
    if stage is None:
        stage = bool(re.match(r"^/mnt/[a-zA-Z]/", str(iso)))
    if not stage:
        yield iso
        return
    # Never cache the user's home, guest RAM, writes or a persistent disk.
    with tempfile.TemporaryDirectory(prefix="meshtor-media-", dir="/tmp") as directory:
        copy = Path(directory) / "live.iso"
        checksum = hashlib.sha256()
        with iso.open("rb") as src, copy.open("xb") as dst:
            while block := src.read(1024*1024):
                checksum.update(block)
                dst.write(block)
        copy.chmod(0o400)
        with copy.open("rb") as verify:
            if hashlib.file_digest(verify, "sha256").digest() != checksum.digest():
                raise OSError("VM media copy failed verification")
        yield copy


def command(iso, number, single=False, *, virgl=False):
    # Host GL presentation and guest 3D must agree. Keep the 2D backend
    # available for WSLg and other hosts where the GL bridge adds latency.
    graphics = ["-vga", "none", "-device", "virtio-vga-gl"] if virgl else ["-vga", "virtio"]
    return ["qemu-system-x86_64", "-name", f"MeshTor OS - Live {number}",
            "-machine", "q35", "-enable-kvm", "-cpu", "host", "-m", "3072", "-smp", "3", *graphics,
            "-display", f"gtk,zoom-to-fit={'off' if single else 'on'},gl={'on' if virgl else 'off'},grab-on-hover=off",
            "-device", "virtio-keyboard-pci", "-device", "virtio-tablet-pci", "-boot", "d", "-cdrom", str(iso),
            "-nic", f"user,model=virtio-net-pci,mac=52:54:00:17:3c:0{number}",
            "-no-reboot", "-monitor", "none", "-serial", "none"]


def viewport(x, y, width, height, index):
    # Allow for Xwayland borders and the GTK menu. Keep both windows on
    # one monitor, even with a second screen to the right of the first.
    w = max(640, min(width // 2 - 94, (height - 175) * 8 // 5))
    h = max(505, w * 5 // 8 + 54)
    return x + index * (width // 2) + 38, y + max(0, (height - h) // 2 - 55), w, h


def window(number, pid):
    title = f"QEMU (MeshTor OS - Live {number})"
    result = subprocess.run(["xwininfo", "-name", title], text=True, capture_output=True, timeout=3)
    match = re.search(r"Window id: (0x[0-9a-fA-F]+) ", result.stdout)
    if not match:
        return None
    xid = match.group(1)
    prop = subprocess.run(["xprop", "-id", xid, "_NET_WM_PID"], capture_output=True, text=True, timeout=3)
    if prop.stdout.strip().endswith(f" = {pid}"):
        return int(xid, 16)
    return None


def arrange(pids):
    # WSLg mirrors X surfaces into Windows. Resizing the exported Windows
    # frame separately can leave stale pixels and the wrong pointer geometry.
    lib = c.CDLL("libX11.so.6")

    def function(name, result, *args):
        f = getattr(lib, name)
        f.restype = result
        f.argtypes = args
        return f

    pointer, integer = c.c_void_p, c.c_int
    display = function("XOpenDisplay", pointer, c.c_char_p)(None)
    if not display:
        raise RuntimeError("An X11 display is required")
    resize = function("XMoveResizeWindow", integer, pointer, c.c_ulong, integer, integer, c.c_uint, c.c_uint)
    sync = function("XSync", integer, pointer, integer)
    try:
        monitors = subprocess.check_output(["xrandr", "--listmonitors"], text=True, timeout=3)
        screens = re.findall(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)", monitors)
        if not screens:
            raise RuntimeError("No X11 monitor")
        width, height, x, y = map(int, next((s for s in screens if s[2:] == ("+0", "+0")), screens[0]))
        remaining = dict(enumerate(pids))
        deadline = time.monotonic() + 14
        while remaining and time.monotonic() < deadline:
            for i, pid in list(remaining.items()):
                xid = window(i + 1, pid)
                if xid:
                    if len(pids) == 1:
                        w, h = min(1280, width-32), min(854, height-80)
                        resize(display, xid, x + (width-w)//2, y + (height-h)//2, w, h)
                    else:
                        resize(display, xid, *viewport(x, y, width, height, i))
                    sync(display, 0)
                    del remaining[i]
            time.sleep(.25)
        if remaining:
            raise RuntimeError("Cannot identify the GTK windows. Check for another live guest.")
    finally:
        function("XCloseDisplay", integer, pointer)(display)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path, nargs="?")
    parser.add_argument("--single", action="store_true", help="Open one desktop at its native size")
    parser.add_argument("--virgl", action="store_true",
                        help="Use guest VirGL and GTK GL on hosts with working 3D acceleration")
    parser.add_argument("--arrange", nargs=2, type=int, metavar=("PID1", "PID2"),
                        help="Position an existing pair using its Linux QEMU process IDs")
    args = parser.parse_args()
    for tool in ("xwininfo", "xprop", "xrandr"):
        if not shutil.which(tool):
            parser.error(f"Install {tool} on the host first")
    if args.arrange:
        return arrange(args.arrange)
    if not args.iso or not args.iso.is_file() or not os.environ.get("DISPLAY"):
        parser.error("Supply an ISO path from an X11 desktop")
    if os.geteuid() == 0 or not os.access("/dev/kvm", os.R_OK | os.W_OK):
        parser.error("Run as a normal user with KVM access")
    env = dict(os.environ, GDK_BACKEND="x11", GSETTINGS_BACKEND="memory")
    with boot_media(args.iso.resolve()) as media:
        guests = [subprocess.Popen(command(media, i, args.single, virgl=args.virgl), env=env)
                  for i in ((1,) if args.single else (1, 2))]
        print("Linux QEMU PIDs", *(p.pid for p in guests), flush=True)
        arrange([p.pid for p in guests])
        for guest in guests:
            guest.wait()


if __name__ == "__main__":
    main()
