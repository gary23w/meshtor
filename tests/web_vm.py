"""Run only on disposable live desktops. Emit aggregates, never addresses or page data."""
import json
import os
import socket
from pathlib import Path
import sys
import time

LIB = Path("/usr/local/lib/meshtor")
sys.path.insert(0, str(LIB))
from web import Browser, GLib, Gtk, WK
from destinations import site_route, viewport

clock = time.monotonic
latency = []
failures = []


def report(label, *values):
    print("BTEST", round(clock(), 2), label, *values, flush=True)
    flags = {"site-compatibility", "sandbox-ephemeral", "script-setting", "viewport", "inert",
             "replacement", "reset-default", "switch-default", "retry-address", "retry-fresh",
             "redirect", "denied", "revoked", "old-stream-closed", "closed"}
    if label in flags:
        passed = values == (1,)
    elif label == "api-bridge-utc-lang-size-storage":
        passed = values == (1,) * 6
    elif label.endswith("-passed"):
        passed = values == (4,)
    else:
        passed = not label.endswith("-unavailable")
    if not passed:
        failures.append(label)


def wait(test, limit=45):
    deadline = clock() + limit
    ctx = GLib.MainContext.default()
    while clock() < deadline:
        for _ in range(12):
            if not ctx.iteration(False):
                break
        if test():
            return True
        time.sleep(.003)
    return False


def settle(delay=.15):
    wait(lambda: False, delay)


def memory():
    # PSS includes WebKit child processes without double counting shared pages.
    entries = [os.getpid()]
    total = 0
    count = 0
    while entries:
        pid = entries.pop()
        root = Path("/proc") / str(pid)
        try:
            for thread in (root / "task").iterdir():
                entries.extend(map(int, (thread / "children").read_text().split()))
            for line in (root / "smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1])
                    count += 1
        except OSError:
            continue
    return round(total / 1024), count


def resource(view):
    data = []

    def done(obj, result, *_):
        try:
            data.append(bytes(obj.get_data_finish(result)))
        except Exception:
            data.append(b"")

    if view.get_main_resource():
        view.get_main_resource().get_data(None, done, None)
        wait(lambda: bool(data), 4)
    return data[0] if data else b""


def verified(view, name):
    data = resource(view)
    if name == "tor":
        try:
            return json.loads(data).get("IsTor") is True
        except (ValueError, AttributeError):
            return False
    if name == "project":
        return view.get_uri().startswith("https://www.torproject.org/") and b"Tor Project" in data
    if name == "onion":
        return ".onion/" in view.get_uri() and b"Tor Project" in data
    return b"Example Domain" in data


def load(b, label, name, url, action=None):
    start = clock()
    (action or (lambda: b.open(url)))()
    ok = wait(lambda: b.site is not None and not getattr(b, "pending", None)
              and (b.site.get_uri() or b.notice.get_visible()) and not b.site.is_loading(), 55)
    elapsed = round((clock() - start) * 1000)
    ok = bool(ok and b.site.get_uri() and verified(b.site, name))
    report(label + "-" + name, int(ok), elapsed,
           round((b.commit-start)*1000) if b.commit > start else -1)
    if not ok:
        if label not in ("previous", "private"):
            failures.append(label + "-" + name)
        if b.site:
            b.site.stop_loading()
    settle()
    return ok


def bench(cls, label, onion):
    start = clock()
    class TimedBrowser(cls):
        commit = 0
        interrupt = False

        def attach(self, local, *args):
            if self.interrupt and not local:
                return super().attach(False, "http://127.0.0.1:1")
            return super().attach(local, *args)

        def failed(self, view, event, uri, error):
            if view == self.site:
                # Fixed categories only. Never report the URI or error text.
                report("site-failure", int(event), int(error.code), int(self.interrupt))
            return super().failed(view, event, uri, error)

        def changed(self, view, event):
            if view == self.site and event == WK.LoadEvent.COMMITTED:
                self.commit = clock()
            super().changed(view, event)

    b = TimedBrowser(None)
    if not wait(lambda: b.enabled, 100):
        report(label + "-unavailable")
        b.window.destroy()
        return
    report(label + "-portal-ms", round(1000 * (clock() - start)), *memory())
    if "--controls" in sys.argv:
        b.toggle.set_active(False)
        protections(b, live=True)
        b.home()
        b.window.destroy()
        settle(.5)
        return
    latency.clear()
    success = 0
    for name, url in [("example", "https://example.com/"),
                      ("repeat", "https://example.com/"),
                      ("tor", "https://check.torproject.org/api/ip"),
                      ("onion", onion)]:
        for attempt in range(2):
            if load(b, label, name, url, b.reload if (name == "repeat" or attempt) and b.site else None):
                success += 1
                break
        if name == "example":
            report(label + "-pss-MiB", *memory())
        if name == "tor" and getattr(b, "scope", None):
            report("site-compatibility", int(not b.scripts and not b.third_party and b.images
                                              and b.portal.get_context() != b.site.get_context()))
    if latency:
        report(label + "-ui-late-ms-p95-max", sorted(latency)[int(len(latency)*.95)], max(latency))
    report(label + "-passed", success)
    if cls is Browser:
        b.home()
        b.toggle.set_active(False)
        protections(b)
    b.home()
    settle(1)
    report(label + "-home-MiB", *memory())
    b.window.destroy()
    settle(.5)


def protections(b, live=False):
    # Keep the original example-domain regression test. A separate pass
    # checks these controls on hosts with independent positive Tor markers.
    name, url = ("tor", "https://check.torproject.org/api/ip") if live else ("example", "https://example.com/")
    if not load(b, "probe", name, url):
        return
    first = b.site.get_context()
    settings = b.site.get_settings()
    report("sandbox-ephemeral", int(first.get_sandbox_enabled() and first.is_ephemeral()))
    report("script-setting", int(not settings.get_enable_javascript()))
    area = b.outside
    width, height = area.get_allocated_width(), area.get_allocated_height()
    expected = viewport(width, height) if b.rounded else (width, height)
    report("viewport", int((b.site.get_allocated_width(), b.site.get_allocated_height()) == expected))
    # Check the normal viewport first, then exercise the actual privacy
    # toggle before checking the rounded dimensions inside the page.
    if not b.rounded:
        b.size_option.set_active(True)
        settle()
        report("viewport", int(b.rounded and
               (b.site.get_allocated_width(), b.site.get_allocated_height()) == viewport(width, height)))
    b.site.load_html("<title>safe</title><script>document.title='unsafe'</script>", url)
    settle(.5)
    report("inert", int(b.site.get_title() == "safe"))
    if not load(b, "enabled", name, url, lambda: b.toggle.set_active(True)):
        return
    report("replacement", int(first != b.site.get_context() and b.scripts))
    del first
    # Controlled, local script only. Never submit measurements to a website.
    script = """<title>fixture</title><script>
    const clean = !navigator.mediaDevices && !window.RTCPeerConnection &&
        !window.AudioContext && !window.webkitAudioContext &&
        !document.createElement('canvas').getContext('webgl') &&
        !window.OffscreenCanvas && !navigator.serviceWorker;
    let storage = 'off';
    try { storage = localStorage.getItem('fixture') || 'fresh';
          localStorage.setItem('fixture','seen'); } catch {}
    document.title = [clean, !window.webkit?.messageHandlers?.mesh, new Date().getTimezoneOffset() === 0,
        navigator.language === 'en-US', innerWidth % 200 === 0 && innerHeight % 100 === 0, storage].join('|')
    </script>"""
    def fixture():
        b.site.load_html(script, url)
        wait(lambda: "|" in (b.site.get_title() or ""), 3)
        title = b.site.get_title() or ""
        values = title.split("|")
        report("api-bridge-utc-lang-size-storage",
               *[int(v == "true") for v in values[:5]], int(values[-1] in ("fresh", "off")))

    fixture()
    if not load(b, "reset", name, url, lambda: b.toggle.set_active(False)):
        return
    report("reset-default", int(not b.scripts))
    if not load(b, "reenabled", name, url, lambda: b.toggle.set_active(True)):
        return
    fixture()
    # Keep the URL private. Compare the new session after crossing origins.
    other, host = ("project", "www.torproject.org") if live else ("example", "example.org")
    if not load(b, "switch", other, "https://" + host + "/"):
        return
    report("switch-default", int(not b.scripts and b.scope[1] == host))
    # Leave the first WebKit proxy broken. A user retry has to make a new
    # isolated connection, even if the stale address is still visible.
    b.interrupt = True
    b.open(url)
    failed = wait(lambda: b.site and not b.pending and b.notice.get_visible() and not b.site.is_loading(), 50)
    report("retry-address", int(failed and b.entry.get_text() == url))
    b.interrupt = False
    if not failed:
        return
    broken, owner = b.site, b.owner
    load(b, "retry", name, url, b.reload)
    report("retry-fresh", int(b.site is not None and b.site != broken and b.owner is not owner
                              and owner.fileno() == -1))
    # A routine HTTPS host redirect must move to the destination's group.
    b.open("https://torproject.org/")
    redirect = wait(lambda: b.site and not b.site.is_loading() and not b.pending
                    and b.scope[1] == "www.torproject.org", 25)
    report("redirect", int(redirect and b"Tor Project" in resource(b.site)))
    # Use a second disposable group to verify the SOCKS transport independently
    # of WebKit's own CSP and keep a half-open stream through an Internet switch.
    previous = b.generation
    owner, route = site_route(previous, "example.org", False)

    def handshake():
        s = socket.create_connection(("127.0.0.1", int(route.rsplit(":", 1)[1])), 2)
        s.sendall(b"\x05\x01\x00")
        assert s.recv(2, socket.MSG_WAITALL) == b"\x05\x00"
        return s

    for name, port in [(b"example.com", 443), (b"example.org", 80)]:
        with handshake() as s:
            s.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + port.to_bytes(2, "big"))
            report("denied", int(s.recv(1) == b""))
    stream = handshake()
    b.portal.evaluate_javascript(
        "void api('create',{listed:false,color:'mint',title:'Local test'})",
        -1, None, None, None, None, None)
    report("revoked", int(wait(lambda: b.site is None and not b.enabled, 7)))
    report("old-stream-closed", int(stream.recv(1) == b""))
    stream.close()
    owner.close()
    try:
        sock, _ = site_route(previous, "example.com", False)
    except OSError:
        report("closed", 1)
    else:
        sock.close()
        report("closed", 0)


def main():
    if Path("/etc/meshtor-installed").exists() or "--disposable" not in sys.argv:
        raise SystemExit("Run with --disposable only on a new live test desktop.")
    def tick():
        now = clock()
        latency.append(round(max(0, (now - tick.last) * 1000 - 25)))
        tick.last = now
        return True

    tick.last = clock()
    GLib.timeout_add(25, tick)
    sites = json.loads((LIB / "browser/sites.json").read_text())
    onion = next(i["url"] for i in sites if i["name"] == "Tor Project")
    if "--before" in sys.argv:
        from web_before import Browser as Before
        bench(Before, "previous", onion)
    else:
        bench(Browser, "private", onion)
    report("done", len(failures))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
