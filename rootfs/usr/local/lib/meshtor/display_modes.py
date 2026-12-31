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


def xrandr(*args):
    return subprocess.run(["xrandr", *args], capture_output=True, text=True,
                          env={**os.environ, "LC_ALL": "C"}, timeout=3, check=True).stdout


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


def configure(virtio):
    """Called only on normal boots. A valid user choice wins over auto-selection."""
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
            if all(name in before and before[name].current and mode in before[name].modes
                   for name, mode in choices.items()):
                try:
                    apply(before, choices)
                    if matches(before, choices):
                        return
                except ERRORS:
                    pass
                restore(before)
        except ERRORS:
            pass
    rendering.configure_display(virtio)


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
    if len(sys.argv) != 4 or "nomodeset" in Path("/proc/cmdline").read_text().split():
        raise SystemExit(2)
    try:
        print(trial(sys.argv[1], tuple(sys.argv[2:])), flush=True)
    except BrokenPipeError:
        # The user closed Home. The trial has already rolled back.
        os._exit(0)
