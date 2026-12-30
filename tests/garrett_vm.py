"""Disposable VM only. Exercise the packaged harness, registry, stdio and real desktop.
Do not install this file in release media. No hosted account, model calls or chat.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib import request

if __name__ != "__main__" or sys.argv[1:] != ["--disposable", "--quick"] or os.getuid() == 0:
    raise SystemExit("Disposable desktop only.")

sys.path.insert(0, "/usr/local/lib/meshtor")
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk
from garrett_host import environment, prepare, PROGRAM
from garrett_bridge import Session
from garrett_editor import Editor
from workbench import Indicator


def report(stage, *data):
    print("BTEST 0", stage, *data, flush=True)


def check(env):
    port = env["NL_PORT"]
    url = "http://127.0.0.1:" + port
    client = request.build_opener(request.ProxyHandler({}), request.HTTPCookieProcessor())

    def call(endpoint, params=None):
        data = json.dumps(params).encode() if params is not None else None
        req = request.Request(url + "/api/v1/" + endpoint, data, {"Origin": url, "Content-Type": "application/json"})
        with client.open(req, timeout=32) as r:
            return json.load(r)

    def tool(name, action, **args):
        nonlocal stage
        stage = action
        # The authenticated direct-tool API accepts mcp_call. Chat resolves
        # plug_meshtor_* via its own registry, checked separately above.
        job = dict(server="meshtor", tool=name, args=dict(action=action, **args))
        value = call("chat/tool", dict(tool="mcp_call", args=json.dumps(job)))["result"]
        data = json.loads(value)
        result = json.loads(data["content"][0]["text"])
        if result.get("error"):
            report("refused", action)
        return result

    def web(action, **args):
        return tool("browser", action, **args)

    def desktop(action, **args):
        return tool("desktop", action, **args)

    def wait_page(tab):
        for _ in range(80):
            time.sleep(.55)
            pages = web("tabs")["tabs"]
            if any(page["tab"] == tab and page["host"] and not page["busy"] for page in pages):
                return
        raise TimeoutError()

    stage = "startup"
    try:
        for _ in range(55):
            try:
                call("health")
                break
            except OSError:
                time.sleep(.6)
        stage = "login"
        assert call("auth/login", dict(email=env["NL_ADMIN_EMAIL"], password=env["NL_ADMIN_PASSWORD"]))["ok"]
        assert call("auth/me")["authed"]
        report("login-pass")
        stage = "plugin"
        items = call("plugins")["plugins"]
        assert any(p["name"] == "meshtor" and len(p["tools"]) == 3 for p in items)
        report("plugin-pass")
        apps = desktop("apps")["apps"]
        target = next(app for app in apps if "mousepad" in app.lower())
        assert desktop("launch", app=target)["opened"]
        time.sleep(1.6)
        windows = desktop("windows")["windows"]
        win = next(key for key, value in windows.items() if "mousepad" in value.lower())
        for action in ("focus", "left", "right", "maximize", "restore"):
            assert desktop(action, window=win)["arranged"] == win
        report("desktop-pass")
        def editor(action, **args):
            return tool("neovim", action, file="sample.py", **args)
        version = editor("open")["revision"]
        change = dict(first=1, count=1, revision=version, text="print('Hello from Neovim')")
        assert editor("replace", **change)["modified"]
        assert editor("read")["text"] == change["text"]
        assert "error" in editor("replace", **change)
        assert not (root / "Projects/sample.py").exists()
        report("neovim-pass")
        assert "error" in web("new", url="http://127.0.0.1:9173/")
        assert not web("tabs")["tabs"]
        for _ in range(90):
            if (Indicator().gate() or {}).get("web"):
                break
            time.sleep(1)
        assert desktop("status")["tor_ready"]
        report("tor-pass")
        first = web("new", url="https://www.debian.org/")["tab"]
        other = web("new")["tab"]
        assert web("navigate", tab=other, url="https://check.torproject.org/api/ip")["tab"] == other
        assert len(web("tabs")["tabs"]) == 2
        assert web("select", tab=first)["tab"] == first
        report("tabs-pass")
        wait_page(first)
        page = web("read", tab=first)
        assert "Debian" in page["untrusted_page_text"] and page["links"]
        assert web("find", text="Debian")["tab"] == first
        wait_page(other)
        data = web("read", tab=other)
        assert json.loads(data["untrusted_page_text"]).get("IsTor") is True
        report("read-pass")
        link = next(l for l in page["links"] if l["host"] == "www.debian.org")
        assert web("follow", tab=first, link=link["link"])["tab"] == first
        wait_page(first)
        assert web("read", tab=first)["untrusted_page_text"]
        assert web("close", tab=other)["closed"] == other
        report("follow-pass")
        stage = "revocation"
        done = threading.Event()

        def revoke():
            session.stop()
            done.set()
        GLib.idle_add(revoke)
        assert done.wait(5) and "error" in web("new")
        report("revoke-pass")
        return True
    except Exception as exc:
        import traceback
        report("failure", stage, type(exc).__name__, getattr(exc, "code", 0), traceback.extract_tb(exc.__traceback__)[-1].lineno)
        return False

def exercise():
    global success
    args = environment(root / "data", channel)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        args["NL_PORT"] = str(s.getsockname()[1])
    args.update(NL_ADMIN_EMAIL="desktop-test@example.invalid", NL_ADMIN_PASSWORD=secrets.token_hex(24),
                HOME=str(root), NL_NO_OLLAMA_TUNE="1", NL_TUNNEL="0")
    with subprocess.Popen([PROGRAM, "--server-only"], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, cwd=root, env=args) as proc:
        try:
            success = check(args)
            report("exit", int(not success))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            GLib.idle_add(Gtk.main_quit)


os.umask(0o077)
success = False
with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as td:
    root = Path(td)
    prepare(root / "data")
    # This app-discovery fixture is local to the disposable profile.
    (root / ".vscode").mkdir()
    command = dict(command="/usr/bin/python3", args=["-I", "-B", "/usr/local/lib/meshtor/garrett_tools.py"])
    (root / ".vscode/mcp.json").write_text(json.dumps({"servers": {"meshtor": command}}))
    channel = root / "desktop"
    session = Session(channel, Editor(channel, root / "Projects"))
    threading.Thread(target=exercise, daemon=True).start()
    Gtk.main()
    session.stop()
raise SystemExit(0 if success else 1)
