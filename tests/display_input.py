"""Measure key-to-display and click-to-display on one isolated QEMU window.

Run only on a private 1600x950 Xvfb with the disposable UI probe. The script
uses XTest for real host input and polls the host framebuffer. No network,
guest clipboard, credentials or persistent profile are involved.
"""
import ctypes as c
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

x = c.CDLL("libX11.so.6")
xt = c.CDLL("libXtst.so.6")
ptr, xid, n = c.c_void_p, c.c_ulong, c.c_int


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, list(args)
    return fn


class XImage(c.Structure):
    _fields_ = [("width", n), ("height", n), ("xoffset", n), ("format", n), ("data", ptr)]


def run():
    if (os.environ.get("DISPLAY") != ":187" or sys.argv[1:] != ["--disposable"] or
            not re.fullmatch(r"/run/meshtor-pair\.[a-zA-Z0-9]{8}/display", str(Path.cwd())) or
            os.environ.get("XAUTHORITY") != str(Path.cwd() / "auth") or not Path("peer1.sock").is_socket()):
        raise SystemExit("Use a disposable display.")
    d = bind(x, "XOpenDisplay", ptr, c.c_char_p)(None)
    root = bind(x, "XDefaultRootWindow", xid, ptr)(d)
    grab = bind(x, "XGetImage", ptr, ptr, xid, n, n, n, n, xid, n)
    free = bind(x, "XDestroyImage", n, ptr)
    press = bind(xt, "XTestFakeKeyEvent", n, ptr, n, n, xid)
    button = bind(xt, "XTestFakeButtonEvent", n, ptr, n, n, xid)
    motion = bind(xt, "XTestFakeMotionEvent", n, ptr, n, n, n, xid)
    symbol = bind(x, "XStringToKeysym", xid, c.c_char_p)
    code = bind(x, "XKeysymToKeycode", n, ptr, xid)
    flush = bind(x, "XFlush", n, ptr)
    info = subprocess.check_output(["xwininfo", "-name", "QEMU (MeshTor OS - Edge test)"], text=True)
    window = int(re.search("Window id: (0x[0-9a-f]+)", info)[1], 16)
    left, top, width, height = [int(re.search(k + r":\s+(-?\d+)", info)[1]) for k in
                                ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")]
    assert width == 1280 and 800 <= height <= 870
    top += height - 800
    bind(x, "XSetInputFocus", n, ptr, xid, n, xid)(d, window, 1, 0)

    def key(*names):
        keys = [code(d, symbol(v.encode())) for v in names]
        assert all(keys)
        for k in keys:
            press(d, k, 1, 0)
        for k in reversed(keys):
            press(d, k, 0, 0)
        flush(d)

    def move(xx, yy):
        motion(d, 0, left+xx, top+yy, 0)
        flush(d)
        time.sleep(.11)

    def click():
        for v in (1, 0):
            button(d, 1, v, 0)
        flush(d)

    def pixels(a, b, w, h):
        pic = grab(d, root, left+a, top+b, w, h, xid(-1), 2)
        assert pic
        data = c.string_at(XImage.from_address(pic).data, 4*w*h)
        free(pic)
        return data

    def measure(rect, action):
        before = pixels(*rect)
        started = time.perf_counter()
        action()
        while time.perf_counter()-started < 1.2:
            after = pixels(*rect)
            # Ignore cursor blinks and capture an actual text or content change.
            if before != after and sum(a != b for a, b in zip(before, after)) > 120:
                return round((time.perf_counter()-started)*1000, 1)
            time.sleep(.002)
        return -1

    def summary(name, values):
        valid = sorted(v for v in values if v > 0)
        print(name, "ms", *values, "median", statistics.median(valid) if valid else -1,
              "misses", len(values)-len(valid), flush=True)

    def typing(name, rect):
        key("m")
        time.sleep(.48)
        times = []
        for j in range(16):
            times.append(measure(rect, lambda: key("w" if j % 2 == 0 else "BackSpace")))
            time.sleep(.095)
        summary(name, times)

    move(157, 151)
    click()
    time.sleep(.55)
    latencies = []
    for j in range(12):
        move(208, 405 if j % 2 == 0 else 151)
        latencies.append(measure((325, 81, 145, 24), click))
        time.sleep(.18)
    summary("navigate", latencies)
    key("Control_L", "k")
    time.sleep(.28)
    typing("launcher", (505, 81, 95, 23))
    key("Escape")
    time.sleep(.5)
    key("Super_L", "b")
    time.sleep(2.3)
    key("Control_L", "l")
    time.sleep(.35)
    typing("address", (138, 63, 155, 29))
    key("Control_L", "Alt_L", "t")
    time.sleep(2.2)
    typing("terminal", (155, 48, 84, 22))
    bind(x, "XCloseDisplay", n, ptr)(d)


if __name__ == "__main__":
    run()
