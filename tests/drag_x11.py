"""Compare expose damage with a busy client on a fresh virtual X server only."""
import ctypes as c
import os
from pathlib import Path
import subprocess
import sys


def exercise():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
    import wallpaper

    server = c.CDLL("libX11.so.6")
    ptr, xid, n = c.c_void_p, c.c_ulong, c.c_int

    def bind(name, result, *args):
        fn = getattr(server, name)
        fn.restype, fn.argtypes = result, list(args)
        return fn

    display = bind("XOpenDisplay", ptr, c.c_char_p)(None)
    assert display
    root = bind("XDefaultRootWindow", xid, ptr)(display)
    window = bind("XCreateSimpleWindow", xid, ptr, xid, n, n, n, n, n, xid, xid)
    show = bind("XMapWindow", n, ptr, xid)
    move = bind("XMoveWindow", n, ptr, xid, n, n)
    grab = bind("XGetImage", ptr, ptr, xid, n, n, n, n, xid, n)
    pixel = bind("XGetPixel", xid, ptr, n, n)
    free = bind("XDestroyImage", n, ptr)
    gc = bind("XCreateGC", ptr, ptr, xid, xid, ptr)
    paint = bind("XFillRectangle", n, ptr, xid, ptr, n, n, n, n)
    ink = bind("XSetForeground", n, ptr, ptr, xid)
    destroy = bind("XDestroyWindow", n, ptr, xid)
    sync = bind("XSync", n, ptr, n)

    def sample():
        # The client draws once, then cannot service Expose while doing work.
        background = window(display, root, 0, 0, 500, 300, 0, 0, 0x111111)
        show(display, background)
        brush = gc(display, background, 0, None)
        ink(display, brush, 0x1267A5)
        paint(display, background, brush, 0, 0, 500, 300)
        drag = window(display, root, 0, 30, 55, 220, 0, 0, 0xA95533)
        show(display, drag)
        for x in range(5, 440, 5):
            move(display, drag, x, 30)
        sync(display, 0)
        image = grab(display, root, 0, 0, 420, 256, xid(-1), 2)
        assert image
        stale = sum(pixel(image, x, 150) != 0x1267A5 for x in range(10, 420, 5))
        free(image)
        destroy(display, drag)
        destroy(display, background)
        sync(display, 0)
        return stale

    before = sample()
    assert wallpaper.retain_windows()
    after = sample()
    print("Incorrect exposed samples out of 82, before and after", before, after)
    assert after == 0
    bind("XCloseDisplay", n, ptr)(display)


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        if "xvfb-run." not in os.environ.get("XAUTHORITY", ""):
            raise SystemExit("Use the isolated test display")
        exercise()
    else:
        subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 800x600x24 -nolisten tcp",
                        sys.executable, "-I", "-B", __file__, "--child"], check=True)
