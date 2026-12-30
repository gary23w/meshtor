"""Disposable UI probe for the live ISO. Never included in distribution media."""
import os
from pathlib import Path
import subprocess
import sys
import time


LIB = Path("/usr/local/lib/meshtor")
sys.path.insert(0, str(LIB))


def report(*args):
    print("BTEST", round(time.monotonic(), 2), *args, flush=True)


def main():
    model = Path("/sys/class/dmi/id/product_name").read_text().strip()
    if (sys.argv[1:] != ["--disposable", "--quick"] or os.getuid() != 1000 or
            Path("/etc/meshtor-installed").exists() or
            "meshtor.private" not in Path("/proc/cmdline").read_text().split() or
            model not in ("UI-1", "UI-2")):
        raise SystemExit(2)
    result = subprocess.run(["glxinfo", "-B"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=12, text=True)
    out = result.stdout.casefold()
    report("gl", int("accelerated: yes" in out), int("virgl" in out),
           int("llvmpipe" in out), int("direct rendering: yes" in out))
    log = Path.home()/".local/share/xorg/Xorg.0.log"
    if log.exists():
        lines = log.read_text(errors="ignore").lower()
        report("xorg", int("glamor x acceleration enabled" in lines),
               int("glamor initialization failed" in lines), int("shadowfb" in lines))
    report("render", int(os.access("/dev/dri/renderD128", os.R_OK | os.W_OK)))
    import web
    report("capability", int(os.environ.get("MESHTOR_ACCELERATED") == "1"))
    local = web.make_view(True)
    report("local-policy", int(local.get_settings().get_hardware_acceleration_policy()))
    local.destroy()
    # Exercise the actual sandbox and compositing path without a live URL.
    view = web.make_view(False, "socks5://127.0.0.1:1", True)
    settings = view.get_settings()
    report("web-policy", int(settings.get_hardware_acceleration_policy()),
           int(settings.get_enable_webgl()), int(view.get_context().get_sandbox_enabled()))
    window = web.Gtk.Window()
    window.add(view)
    window.show_all()
    def seen(page, event):
        if event == web.WK.LoadEvent.FINISHED:
            web.GLib.timeout_add(180, web.Gtk.main_quit)
    view.connect("load-changed", seen)
    view.connect("web-process-terminated", lambda *_: report("terminated"))
    web.GLib.timeout_add(6000, web.Gtk.main_quit)
    view.load_html("<title>Rendered</title><p style='transform:translateZ(0)'>Local display check</p>",
                   "https://display.invalid/")
    web.Gtk.main()
    # The title notification may reach GTK after load-changed.
    report("synthetic", int(view.get_title() == "Rendered"))
    window.destroy()
    report("ready-ui")


if __name__ == "__main__":
    main()
