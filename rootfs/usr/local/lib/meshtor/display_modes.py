"""Advertised X11 modes and a display trial independent of the GTK process."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from durable import save_preference

SECONDS = 15
ERRORS = (OSError, ValueError, subprocess.SubprocessError)


@dataclass
class Display:
    name: str
    pos: str
    modes: list = field(default_factory=list)
    current: tuple | None = None
    preferred: tuple | None = None


def displays(query):
    """Keep the real mode name, including suffixes such as 1280x800_120."""
    active = {}
    screen = None
    for row in query.splitlines():
        fields = row.split()
        if not fields:
            continue
        if not row[0].isspace():
            screen = None
            if fields[1:2] == ["connected"]:
                geometry = re.search(r" \d+x\d+\+(\d+)\+(\d+)(?: |$)", row)
                if geometry:
                    screen = Display(fields[0], "x".join(geometry.groups()))
                    active[screen.name] = screen
        elif screen and re.match(r"^\d+x\d+", fields[0]):
            # XRandR prints a blank in the current-mode column before a lone '+'.
            for value in re.sub(r"\s+\+", "+", row).split()[1:]:
                if re.fullmatch(r"\d+(?:\.\d+)?[*+]*", value):
                    mode = fields[0], value.rstrip("*+")
                    if mode not in screen.modes:
                        screen.modes.append(mode)
                    if "*" in value:
                        screen.current = mode
                    if "+" in value and not screen.preferred:
                        screen.preferred = mode
    return active


def xrandr(*args, timeout=3):
    return subprocess.run(["xrandr", *args], capture_output=True, text=True,
                          env={**os.environ, "LC_ALL": "C"}, timeout=timeout, check=True).stdout


def query(*, current=False):
    # Browsing Settings only needs the server's existing RandR snapshot.
    # Refresh, startup, the trial guard and rollback still probe the outputs.
    return displays(xrandr("--current" if current else "--query"))


def path():
    return Path.home() / ".config" / "meshtor" / "displays"


def saved():
    try:
        with path().open("rb") as file:
            data = json.loads(file.read(4097))
        if isinstance(data, dict) and all(isinstance(v, list) and len(v) == 2 and
                                          all(isinstance(t, str) for t in v) for v in data.values()):
            return {k: tuple(v) for k, v in data.items()}
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def save(choices):
    save_preference(path(), json.dumps(choices).encode())


def arguments(screen, mode):
    if mode not in screen.modes:
        raise ValueError("Unsupported timing")
    return ["--output", screen.name, "--mode", mode[0], "--rate", mode[1], "--pos", screen.pos]


def apply(screens, choices):
    """Leave every other connector, rotation and primary assignment alone."""
    args = []
    for name, mode in choices.items():
        args.extend(arguments(screens[name], mode))
    xrandr(*args)


def matches(before, choices):
    after = query()
    return before.keys() == after.keys() and all(
        after[name].current == choices.get(name, screen.current) and after[name].pos == screen.pos
        for name, screen in before.items())


def restore(before):
    # A failed query or a disabled CRTC must not prevent an attempt to
    # reactivate the last working mode. Only use timings from that snapshot.
    choices = {name: screen.current for name, screen in before.items() if screen.current}
    try:
        now = query()
        choices = {name: mode for name, mode in choices.items() if name not in now or
                   now[name].current != mode or now[name].pos != before[name].pos}
    except ERRORS:
        pass
    try:
        if choices:
            apply(before, choices)
        return matches(before, {})
    except ERRORS:
        return False


CUSTOM = re.compile(r"(\d{3,4})x(\d{3,4})_mt(\d{2,3})")


def virtual_only(screens):
    return (set(screens) == {"Virtual-1"} and Path("/sys/module/virtio_gpu").exists()
            and "nomodeset" not in Path("/proc/cmdline").read_text().split())


def live_console():
    flags = Path("/proc/cmdline").read_text().split()
    return ("boot=live" in flags and "video=Virtual-1:1280x800M@120" in flags
            and "nomodeset" not in flags)


def console_mode(screen):
    # Use the kernel's actual CVT mode. The synthetic 1280x800_120 has a
    # different pixel clock and forces a disable/enable on every VT change.
    return next((m for m in screen.modes if m[0] == "1280x800"
                 and abs(float(m[1]) - 120) < .1), None)


def refresh_desktop():
    # The initial handoff to X can also leave QEMU showing its blank
    # placeholder. Reallocate the root pixmap before starting the WM. The
    # output stays at the same resolution and refresh throughout.
    for size in ("1288x800", "1280x800"):
        try:
            xrandr("--fb", size)
        except ERRORS:
            # Always attempt the original size even after a timeout.
            pass


def logout():
    """Give VirtIO a standard scanout before X hands the display back to fbcon."""
    previous = None
    try:
        if Path("/sys/module/virtio_gpu").exists():
            screens = displays(xrandr("--current", timeout=.4))
            if virtual_only(screens):
                screen = screens["Virtual-1"]
                mode = console_mode(screen) if live_console() else None
                if not mode:
                    # Older boots only have the standard low-refresh timings.
                    mode = next((m for size in ("800x600", "1024x768") for m in screen.modes
                                 if m[0] == size and 59 <= float(m[1]) <= 61), None)
                if screen.current and mode and screen.current != mode:
                    previous = screens
                    xrandr(*arguments(screen, mode), timeout=.6)
    except ERRORS:
        # A missing or unresponsive display must never prevent logout.
        pass
    try:
        subprocess.run(["loginctl", "terminate-session", "self"], check=True)
    except ERRORS:
        if previous:
            restore(previous)
        raise


def modeline(width, height, hz):
    """CVT timings from the same library used by Xorg. Only for virtual outputs."""
    import ctypes as c
    if not (640 <= width <= 3840 and width % 8 == 0 and 480 <= height <= 2160 and 50 <= hz <= 240):
        raise ValueError("Invalid virtual mode")

    class Timing(c.Structure):
        _fields_ = [("width", c.c_uint32), ("height", c.c_uint32), ("rate", c.c_float),
                    ("sync", c.c_float), ("clock", c.c_uint64),
                    *[(k, c.c_uint16) for k in ("hs", "he", "ht", "vs", "ve", "vt")],
                    ("flags", c.c_int)]

    generate = c.CDLL("libxcvt.so.0").libxcvt_gen_mode_info
    generate.argtypes = [c.c_int, c.c_int, c.c_float, c.c_bool, c.c_bool]
    generate.restype = c.POINTER(Timing)
    result = generate(width, height, hz, False, False)
    if not result:
        raise ValueError("No CVT timing")
    try:
        t = result.contents
        # Xorg accepts a kHz clock. Keep the CVT blanking intervals but
        # avoid the 250 kHz clock quantisation intended for physical CRTs.
        clock = round(t.ht * t.vt * hz / 1000)
        if (t.width, t.height) != (width, height) or not 0 < clock < 2_147_483:
            raise ValueError("Unsupported timing")
        return [f"{width}x{height}_mt{hz}", f"{clock/1000:.3f}",
                *map(str, (width, t.hs, t.he, t.ht, height, t.vs, t.ve, t.vt)),
                "+hsync" if t.flags & 1 else "-hsync", "+vsync" if t.flags & 4 else "-vsync"]
    finally:
        c.CDLL(None).free(c.cast(result, c.c_void_p))


def register(width, height, hz):
    screens = query()
    if not virtual_only(screens):
        raise ValueError("Requires a single VirtIO output")
    args = modeline(width, height, hz)
    available = screens["Virtual-1"].modes
    mode = next((m for m in available if m[0] == args[0]), None)
    if mode:
        return mode
    if sum(bool(CUSTOM.fullmatch(m[0])) for m in available) >= 16:
        raise ValueError("Too many modes in this session")
    xrandr("--newmode", *args)
    try:
        xrandr("--addmode", "Virtual-1", args[0])
    except ERRORS:
        xrandr("--rmmode", args[0])
        raise
    active = query().get("Virtual-1")
    return next((m for m in active.modes if m[0] == args[0]), None) if active else None


def configure(virtio):
    """Return true for the shared live mode. A valid saved choice wins."""
    import rendering
    choices = saved()
    if choices:
        try:
            before = query()
            if virtio and set(before) == {"Virtual-1"} and "Virtual-1" in choices:
                screen = before["Virtual-1"]
                mode = choices[screen.name][0]
                if mode in ("1280x800_120", "1280x800") and not any(m[0] == mode for m in screen.modes):
                    rendering.add_virtual_mode(xrandr, mode)
                    before = query()
                elif match := CUSTOM.fullmatch(mode):
                    register(*map(int, match.groups()))
                    before = query()
            if all(name in before and before[name].current and mode in before[name].modes
                   for name, mode in choices.items()):
                try:
                    apply(before, choices)
                    if matches(before, choices):
                        return False
                except ERRORS:
                    pass
                restore(before)
        except ERRORS:
            pass
    if virtio and live_console():
        try:
            screens = query()
            if set(screens) == {"Virtual-1"}:
                screen = screens["Virtual-1"]
                mode = console_mode(screen)
                if mode:
                    if screen.current != mode:
                        apply(screens, {screen.name: mode})
                    return True
        except ERRORS:
            pass
    rendering.configure_display(virtio)
    return False


def confirmation():
    # The pipe is owned by Home. A closed pipe, including a crash, cancels.
    deadline = time.monotonic() + SECONDS
    print("ready", flush=True)
    return (bool(select.select([sys.stdin], [], [], SECONDS)[0])
            and os.read(sys.stdin.fileno(), 1) == b"K" and time.monotonic() < deadline)


def trial(name, mode, confirm=confirmation):
    before = query()
    if (not before or name not in before or mode not in before[name].modes
            or not all(s.current for s in before.values())):
        return "unavailable"
    choices = {name: mode}
    result = "failed"
    try:
        apply(before, choices)
        if matches(before, choices):
            if not confirm():
                result = "reverted"
            elif matches(before, choices):
                previous = saved()
                previous = {k: v for k, v in previous.items() if k in before and before[k].current == v}
                save({**previous, **choices})
                return "kept"
    except ERRORS:
        pass
    return result if restore(before) else "check"


if __name__ == "__main__":
    if sys.argv[1:] == ["--logout"]:
        logout()
        raise SystemExit(0)
    if len(sys.argv) != 4 or "nomodeset" in Path("/proc/cmdline").read_text().split():
        raise SystemExit(2)
    try:
        print(trial(sys.argv[1], tuple(sys.argv[2:])), flush=True)
    except BrokenPipeError:
        # The user closed Home. The trial has already rolled back.
        os._exit(0)
