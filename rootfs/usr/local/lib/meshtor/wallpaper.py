"""A solid X11 root or an explicitly selected background."""
import os
import re
import subprocess
import sys
from pathlib import Path


def retain_windows(window=None):
    """Let X11 repaint either one window or the entire desktop from backing pixmaps."""
    import ctypes as c
    try:
        x = c.CDLL("libX11.so.6")
        composite = c.CDLL("libXcomposite.so.1")
    except OSError:
        return None
    dpy, xid, number = c.c_void_p, c.c_ulong, c.c_int
    x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [c.c_char_p], dpy
    x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [dpy], xid
    x.XCloseDisplay.argtypes = [dpy]
    x.XSync.argtypes = [dpy, number]
    composite.XCompositeQueryExtension.argtypes = [dpy, c.POINTER(number), c.POINTER(number)]
    composite.XCompositeQueryVersion.argtypes = [dpy, c.POINTER(number), c.POINTER(number)]
    redirect = (composite.XCompositeRedirectSubwindows if window is None
                else composite.XCompositeRedirectWindow)
    redirect.argtypes = [dpy, xid, number]
    redirect.restype = None
    display = x.XOpenDisplay(None)
    if not display:
        return None
    a, b = number(), number()
    if not (composite.XCompositeQueryExtension(display, c.byref(a), c.byref(b))
            and composite.XCompositeQueryVersion(display, c.byref(a), c.byref(b))):
        x.XCloseDisplay(display)
        return None
    # CompositeRedirectAutomatic. The server owns updates. Keep the display
    # connection for the session, across palette switches and WM restarts.
    redirect(display, x.XDefaultRootWindow(display) if window is None else window, 0)
    x.XSync(display, 0)
    return display


def release_windows(display):
    # Closing the redirect owner's connection releases XComposite backing.
    import ctypes as c
    close = c.CDLL("libX11.so.6").XCloseDisplay
    close.argtypes = [c.c_void_p]
    close(display)


def apply(palette, size=None):
    import backgrounds
    import desktop_print
    custom = desktop_print.active()
    if custom and custom["wall"] != "keep":
        try:
            subprocess.run(["xsetroot", "-solid", palette.panel], timeout=2)
            if custom["wall"] == "plate":
                subprocess.run([sys.executable, "-IB", __file__, "--print"], timeout=6, check=True)
            return True
        except (OSError, subprocess.SubprocessError):
            return False
    key, fit = backgrounds.current()
    if key != "theme":
        try:
            subprocess.run([sys.executable, "-IB", __file__, key, fit], timeout=6, check=True)
            return True
        except (OSError, subprocess.SubprocessError):
            default(palette, size)
            return False
    default(palette, size)


def default(palette, size=None):
    # A solid root scales without redrawing a bitmap on every display.
    try:
        subprocess.run(["xsetroot", "-solid", palette.bg], timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import backgrounds
    if sys.argv[1:] == ["--print"]:
        import desktop_print
        value = desktop_print.active()
        reply = subprocess.check_output(["xrandr", "--current"], text=True, timeout=2)
        size = re.search(r"current (\d+) x (\d+)", reply)
        raise SystemExit(0 if value and size and desktop_print.paint(value, *map(int, size.groups())) else 1)
    key, fit = sys.argv[1:]
    raise SystemExit(0 if fit in backgrounds.FIT and backgrounds.paint(backgrounds.image(key), fit) else 1)
