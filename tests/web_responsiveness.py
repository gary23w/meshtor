"""Offline test of Web's native toolbar, gateway handoff and hidden Internets page.

Run inside a disposable image with an isolated display, only loopback and no
running MeshTor services. No Tor circuit, external site or user input is used.
"""
import json
from pathlib import Path
import sys
import threading
from time import monotonic, sleep, time
from unittest.mock import Mock


def wait(test, seconds=6):
    end = monotonic() + seconds
    context = web.GLib.MainContext.default()
    while not test():
        if monotonic() > end:
            raise RuntimeError("Offline Web fixture timed out")
        if not context.iteration(False):
            sleep(.0005)


def settle(seconds):
    until = monotonic() + seconds
    wait(lambda: monotonic() >= until, seconds + 2)


def evaluate(view, script):
    result = []

    def done(obj, task):
        result.append((obj, task))

    view.evaluate_javascript(script, -1, None, None, None, done)
    wait(lambda: result)
    obj, task = result[0]
    return obj.evaluate_javascript_finish(task).to_string()


def ms(start):
    return round(1000 * (monotonic() - start), 2)


def measure(hub):
    data = {}
    started = monotonic()
    tabs = web.WebTabs()
    page = tabs.current()
    wait(lambda: page.waiting and page.portal and not page.portal.is_loading())
    data["portal_ms"] = ms(started)
    assert page.portal.get_context().get_sandbox_enabled()
    assert page.portal.get_context().is_ephemeral()
    assert evaluate(page.portal, "document.querySelectorAll('#sites .site').length") == "6"

    # Exercise the real Gtk.Entry changed signal while a wakeup is in flight.
    page.entry.grab_focus()
    page.entry.set_text("https://example.org/")
    page.entry.emit("activate")
    assert page.initial
    settle(.015)
    page.entry.set_text("second draft")
    assert not page.initial and not page.pending and page.entry.get_text() == "second draft"
    data["edit_canceled"] = True

    # Test an explicit GET waiting on local Tor readiness. Stop immediately
    # before route allocation. The OS gate and HTTP client are both real.
    for label, age in (("portal", None), ("new", 0), ("idle", 46)):
        if age is not None:
            current = tabs.add()
            current.started -= age * 1_000_000
        else:
            current = page
        wait(lambda: current.waiting)
        opened = []

        def received(target):
            opened.append(target)
            current.cancel_initial()

        current.open = received
        settle(.03)
        current.entry.set_text("https://example.org/")
        current.entry.emit("activate")
        assert current.initial and not opened
        settle(.06)
        with hub.lock:
            hub.zone = Mock()
            hub.zone.sock.recv.return_value = b"OK\n"
            hub.routes()
            start = monotonic()
        wait(lambda: opened)
        data[label + "_handoff_ms"] = ms(start)
        assert opened == ["https://example.org/"]
        del current.open
        if age is not None:
            tabs.remove(current)
        with hub.lock:
            hub.zone = hub.current_zone = None

    # Use the same ordinary site view and security policy as web_interaction.
    with hub.lock:
        hub.zone = Mock()
        hub.zone.sock.recv.return_value = b"OK\n"
        hub.routes()
    wait(lambda: page.enabled)
    # A native address-bar wakeup may precede the visible directory's
    # own next refresh. Start the hidden comparison with both in sync.
    evaluate(page.portal, "poll(); true")
    settle(.15)
    assert evaluate(page.portal, "!!allowed()") == "true"
    page.scope = ("https", "example.org")
    page.scripts = True
    page.site = page.attach(False, "socks5://127.0.0.1:9")
    page.views.set_visible_child(page.outside)
    assert page.site.get_context().get_sandbox_enabled()
    assert page.site.get_context().is_ephemeral()
    assert page.site.get_context() != page.portal.get_context()
    page.site.load_html('<!doctype html><title>List</title><input><main></main>'
                        '<script>document.querySelector("main").innerHTML = '
                        '"<p>Sample row</p>".repeat(1200)</script>', "https://example.org/")
    wait(lambda: page.page_finished)
    assert evaluate(page.site, "document.querySelectorAll('p').length") == "1200"
    assert evaluate(page.portal, "document.hidden") == "true"
    page.route_details()
    assert "First document" in page.timing_label.get_text()
    assert "example.org" not in page.timing_label.get_text()
    page.timing.popdown()
    settle(.25)
    before = hub.state.call_count
    edits = []
    watch = page.entry.connect("changed", lambda *_: edits.append(monotonic()))
    full_updates = []
    original = page.update

    def count():
        full_updates.append(monotonic())
        original()

    page.update = count
    page.site.grab_focus()
    gaps = []
    previous = monotonic()

    def tick():
        nonlocal previous
        gaps.append(ms(previous))
        previous = monotonic()
        return True

    timer = web.GLib.timeout_add(8, tick)
    trials = []
    for i in range(8):
        # A scrolling document updates its visible section several times
        # before paint. Only the final address may remain in the toolbar.
        start = monotonic()
        evaluate(page.site, f"""(() => {{
            for(let j=0;j<10;j++) history.replaceState(null, "", "/list/{i}/" + j);
            scrollBy(0,300);
            return true;
        }})()""")
        wait(lambda: page.entry.get_text() == f"https://example.org/list/{i}/9")
        trials.append(ms(start))
        settle(.06)
    web.GLib.source_remove(timer)
    page.entry.disconnect(watch)
    data.update(location_ms=trials, toolbar_updates=len(full_updates), entry_changes=len(edits),
                longest_tick_ms=max(gaps))
    page.entry.grab_focus()
    page.entry.set_text("")
    draft = "unfinished draft"
    for i, char in enumerate(draft):
        page.entry.insert_text(char, i)
        page.entry.set_position(i + 1)
        evaluate(page.site, f'history.replaceState(null,"","/writing/{i}"); true')
        settle(.025)
        assert page.entry.get_text() == draft[:i+1] and page.entry.get_position() == i+1
    data["draft_characters"] = len(draft)
    settle(5.4)
    data["hidden_snapshots"] = hub.state.call_count - before
    # A hidden page must still notice revocation and reload the full state.
    with hub.lock:
        hub.change(dict(generation=hub.generation, action="preferences", color="amber", web=False))
    evaluate(page.portal, "poll(); true")
    wait(lambda: not page.enabled and page.site is None and page.generation == hub.generation)
    assert hub.state.call_count > before + data["hidden_snapshots"]
    assert page.views.get_visible_child() == page.portal
    # WebKit receives the visibility change from GTK asynchronously.
    wait(lambda: evaluate(page.portal, "document.hidden") == "false", 2)
    data["revoked"] = True
    print(json.dumps(data), flush=True)
    web.GLib.idle_add(tabs.window.destroy)
    web.Gtk.main()


if __name__ == "__main__":
    if (sys.argv[1:] != ["--disposable"] or Path("/etc/meshtor-installed").exists()
            or Path("/run/meshtor/control").exists()
            or {p.name for p in Path("/sys/class/net").iterdir()} != {"lo"}):
        raise SystemExit("Use --disposable in an isolated test image with loopback only and no gateway.")
    sys.path.insert(0, "/usr/local/lib/meshtor")
    import portal
    import web

    hub = portal.Hub("global", "/nonexistent")
    hub.state = Mock(wraps=hub.state)
    for index in range(80):
        hub.ads[str(index)] = dict(expires=time() + 3600, name=f"Sample {index}", locked=False)
    with portal.LocalServer(hub) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            measure(hub)
        finally:
            server.shutdown()
            hub.close()
