"""A session-local graphics capability hint. Never persist adapter details."""
import os
from pathlib import Path
import re
import subprocess
from typing import NamedTuple

from durable import save_preference


class Preferences(NamedTuple):
    hardware: bool = True
    web: bool = True
    backing: str = "auto"


def path():
    return Path.home() / ".config" / "meshtor" / "graphics"


def preferences():
    try:
        with path().open("rb") as file:
            data = file.read(7)
        if re.fullmatch(rb"[01][01](auto|0|1)", data):
            return Preferences(data[0:1] == b"1", data[1:2] == b"1", data[2:].decode())
    except OSError:
        pass
    return Preferences()


def save(prefs):
    if prefs.backing not in ("auto", "0", "1"):
        raise ValueError("Unknown window buffering option")
    save_preference(path(), f"{int(prefs.hardware)}{int(prefs.web)}{prefs.backing}".encode())


def rain_threads():
    try:
        with path().with_name("rain-threads").open("rb") as file:
            data = file.read(2)
        if re.fullmatch(rb"[1-8]", data) and int(data) <= (os.cpu_count() or 1):
            return data.decode()
    except OSError:
        pass
    return "auto"


def save_threads(value):
    if not re.fullmatch(r"auto|[1-8]", value):
        raise ValueError("Unknown thread count")
    save_preference(path().with_name("rain-threads"), value.encode())


def software():
    return os.getenv("MESHTOR_SOFTWARE_RENDERING") == "1" or not preferences().hardware


def choose_mode(query, virtio):
    """Pick a startup mode for a single active output, keeping native resolution."""
    outputs = [line.split() for line in query.splitlines() if " connected " in line]
    if len(outputs) != 1:
        return None
    output = outputs[0][0]
    mode = next((m[1] for t in outputs[0]
                 if (m := re.fullmatch(r"(\d+x\d+)[+-]\d+[+-]\d+", t))), None)
    if not mode:
        return None
    width, height = map(int, mode.split("x"))
    # Fitting the VM console to the launcher can advertise 1064x800 or
    # 1280x708. Keep the normal desktop timing independent of the console.
    if virtio and output == "Virtual-1" and (width < 1024 or height < 720 or
                                             (width <= 1280 and height == 800)):
        return output, "1280x800_120", None
    # Native panels only get a rate explicitly listed for the current mode.
    for row in query.splitlines():
        fields = row.split()
        if not fields or fields[0] != mode or "*" not in row:
            continue
        rates = [v for v in fields[1:] if re.fullmatch(r"\d+(?:\.\d+)?[*+]*", v)]
        current = next((float(v.rstrip("*+")) for v in rates if "*" in v), None)
        if not current or current >= 119:
            return None
        faster = [float(v.rstrip("*+")) for v in rates if float(v.rstrip("*+")) > current]
        if faster:
            return output, mode, min(faster, key=lambda hz: (hz < 119, abs(hz - 120)))
    return None


def add_virtual_mode(xrandr, name):
    clock = {"1280x800_120": "167.53", "1280x800": "83.50"}[name]
    xrandr("--newmode", name, clock, "1280", "1352", "1480", "1680",
           "800", "803", "809", "831", "-hsync", "+vsync")
    xrandr("--addmode", "Virtual-1", name)


def configure_display(virtio):
    def xrandr(*args):
        return subprocess.run(["xrandr", *args], capture_output=True, text=True, timeout=2,
                              env={**os.environ, "LC_ALL": "C"})

    try:
        query = xrandr("--query").stdout
        choice = choose_mode(query, virtio)
        if not choice:
            return
        output, mode, rate = choice
        if rate is not None:
            xrandr("--output", output, "--mode", mode, "--rate", str(rate))
            return
        # Only VirtIO gets synthetic timings. Some hosts reject custom modes.
        for name in (mode, "1280x800"):
            if not any(row.split()[:1] == [name] for row in query.splitlines()):
                add_virtual_mode(xrandr, name)
            if xrandr("--output", output, "--mode", name).returncode == 0:
                return
        xrandr("--output", output, "--mode", "1280x768")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass


def retain_static(virtio, has_gl):
    """In accelerated VMs, back the static Home and Tools windows individually."""
    if not (virtio and has_gl):
        return False
    return (os.environ.get("MESHTOR_WINDOW_BACKING") or preferences().backing) == "auto"


def retain_windows(virtio, has_gl):
    """Keep drag backing on physical displays and software-only guests."""
    override = os.environ.get("MESHTOR_WINDOW_BACKING") or preferences().backing
    if override in ("0", "1"):
        return override == "1"
    return not (virtio and has_gl)


def session_gl():
    """Read the renderer with the capability check, without a second GL context."""
    if os.getenv("MESHTOR_SOFTWARE_RENDERING") == "1":
        return False, None
    # A local X server can supply the descriptor through DRI3. Check the
    # actual context without assuming any particular GPU or DRM node range.
    local = os.getenv("DISPLAY", "").startswith(":")
    if not local and not os.access("/dev/dri", os.R_OK | os.X_OK):
        return False, None
    try:
        result = subprocess.run(["/usr/bin/glxinfo", "-B"], timeout=2,
                                env={**os.environ, "LC_ALL": "C"},
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False, None
    if result.returncode:
        return False, None
    name = next((s.partition(b":")[2].strip() for s in result.stdout.splitlines()
                 if s.startswith(b"OpenGL renderer string:")), b"")
    name = name.decode("utf-8", "replace")
    lines = {line.strip().lower() for line in result.stdout.splitlines()}
    hardware = (b"direct rendering: yes" in lines and b"accelerated: yes" in lines
                and not any(driver in result.stdout.lower()
                            for driver in (b"llvmpipe", b"softpipe", b"swrast", b"basic render driver",
                                           b"swiftshader", b"software rasterizer", b"warp adapter")))
    return hardware, name if name.isprintable() and 0 < len(name.encode()) <= 256 else None


def detect():
    return session_gl()[0]


def launch_home(renderer):
    """Pass the VM's session renderer only to Home via a private pipe."""
    command = ["/usr/local/bin/mesh-home"]
    if not renderer:
        return subprocess.Popen(command)
    read, write = os.pipe()
    with os.fdopen(read, "rb") as source:
        with os.fdopen(write, "wb") as target:
            target.write(renderer.encode() + b"\n")
        return subprocess.Popen([*command, "--session-renderer"], stdin=source)


def accelerated():
    prefs = preferences()
    return (prefs.hardware and prefs.web and os.getenv("MESHTOR_ACCELERATED") == "1" and
            os.getenv("MESHTOR_SOFTWARE_RENDERING") != "1" and
            os.getenv("WEBKIT_DISABLE_DMABUF_RENDERER") != "1")
