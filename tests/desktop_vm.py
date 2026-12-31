"""Disposable live ISO checks only. Do not install in the distribution."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from gi.repository import GLib, Gtk

from desktop import NAV, ORBIT, appearance, create_project


def report(*values):
    print("BTEST", round(time.monotonic(), 2), "desktop", *values, file=sys.stderr, flush=True)


def exercise(desktop):
    if (Path("/etc/meshtor-installed").exists() or os.getuid() != 1000
            or "meshtor.owner" in Path("/proc/cmdline").read_text().split()):
        return False
    pages = [name for name, _ in NAV] + ["Home"]
    steps = pages + ["Agent Garrett", "0rcus", "Standard"] * 3 + ["end"]
    latencies = []
    report("start")
    def step():
        stage = steps.pop(0)
        start = time.monotonic()
        if stage in appearance.THEMES:
            appearance.write(stage)
            desktop.poll()
            report("theme", stage, int(desktop.theme == stage))
        elif stage in pages:
            desktop.go(stage)
            names = [b.get_accessible().get_name() for b in desktop.nav.values()]
            report(stage, int(bool(desktop.content.get_children()) and all(names)))
        else:
            report("slowest-ms", round(max(latencies)*1000))
            desktop.shortcuts[0].grab_focus()
            return False
        latencies.append(time.monotonic() - start)
        return True
    GLib.timeout_add(900, step)
    desktop.pool.submit(local)
    return False


def local():
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        for starter, actions in [
                ("c", [["make"], ["./hello"]]),
                ("python", [["python3", "main.py"], ["python3", "-m", "venv", "env"],
                            ["env/bin/python", "-c", "import json"]]),
                ("audit", [["python3", "verify.py"]])]:
            folder = create_project(root, starter, starter).parent
            ok = all(subprocess.run(cmd, cwd=folder, capture_output=True, timeout=30).returncode == 0
                     for cmd in actions)
            report(starter, int(ok))
        for program, cmd in [
                ("git", ["git", "init", "-q"]),
                ("gl", ["glxinfo", "-B"]),
                ("vulkan", ["vulkaninfo", "--summary"]),
                ("audio", ["systemctl", "--user", "is-active", "pipewire", "wireplumber"]),
                ("firewall", ["systemctl", "is-active", "nftables"]),
                ("speech", ["orca", "--version"])]:
            try:
                ok = subprocess.run(cmd, cwd=raw, capture_output=True, timeout=10).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            report(program, int(ok))
        game = subprocess.Popen(ORBIT, cwd=raw, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        report("game", int(game.poll() is None))
        if game.poll() is None:
            game.terminate()
        game.wait(timeout=4)
