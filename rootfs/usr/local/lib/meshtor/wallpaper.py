"""One static X11 bitmap. Leave no process, animation or user data behind."""
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile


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


def landscape(width, height):
    """One-bit contour lines. Cairo A1 and XBM both use low bits first on x86."""
    import cairo
    image = cairo.ImageSurface(cairo.FORMAT_A1, width, height)
    pen = cairo.Context(image)
    pen.set_antialias(cairo.ANTIALIAS_NONE)
    pen.set_line_width(1)
    # Leave the centre quiet. Each corner is part of a larger sweep.
    scale = max(4, min(11, height // 105))
    for _ in range(2):
        for i in range(22):
            gap = (i - 10) * scale
            pen.move_to(-2, height * .49 + gap)
            pen.curve_to(width * .14, height * .48 + gap, width * .06 + gap, height * .17 + gap,
                         width * .25, height * .16 + gap)
            pen.curve_to(width * .43, height * .15 + gap, width * .40 + gap, height * .07,
                         width * .51 + gap, -2)
            pen.stroke()
        pen.translate(width, height)
        pen.scale(-1, -1)
    image.flush()
    stride = (width + 7) // 8
    raw = image.get_data()
    pitch = image.get_stride()
    bits = b"".join(raw[y * pitch:y * pitch + stride] for y in range(height))
    yield f"#define mesh_width {width}\n#define mesh_height {height}\nstatic unsigned char mesh_bits[] = {{\n"
    for i in range(0, len(bits), 24):
        yield "0x" + bits[i:i+24].hex(",", 1).replace(",", ",0x") + ",\n"
    yield "};\n"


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
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        subprocess.run(["xsetroot", "-solid", palette.bg], timeout=2)
        if palette.variant == "garrett":
            return
        if size is None:
            reply = subprocess.check_output(["xrandr", "--current"], text=True, timeout=2)
            match = re.search(r"current (\d+) x (\d+)", reply)
            if not match:
                return
            size = map(int, match.groups())
        width, height = size
        if not (480 <= width <= 4096 and 320 <= height <= 2400):
            return
        with NamedTemporaryFile(mode="w", dir=runtime) as bitmap:
            bitmap.writelines(landscape(width, height))
            bitmap.flush()
            subprocess.run(["xsetroot", "-fg", palette.thread, "-bg", palette.bg,
                            "-bitmap", bitmap.name], timeout=3)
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
