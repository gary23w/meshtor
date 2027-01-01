"""Exercise the installed browser on an isolated desktop with loopback only.

Run with python3 -IB tests/web_files.py --disposable inside the image. The
HTTP fixture answers WebKit locally and never looks up or forwards a request.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import socket
import sys
import threading
import time
from unittest.mock import patch
from urllib.parse import urlsplit

if (__name__ != "__main__" or not __debug__ or sys.argv[1:] != ["--disposable"]
        or os.getuid() == 0 or {name for _, name in socket.if_nameindex()} != {"lo"}
        or Path("/etc/meshtor-installed").exists()):
    raise SystemExit("Use a disposable, offline desktop with only loopback.")

sys.path.insert(0, "/usr/local/lib/meshtor")
import web
from destinations import AHMIA
from web import GLib, Gtk, WK


BASE = "http://" + AHMIA[1]
OTHER = "http://other." + AHMIA[1]
PAGE = b"""<!doctype html><title>Restricted</title><p>Ordinary page</p>
<script>
    document.title = "Active";
    alert("Test");
    if (!confirm("Test") && prompt("Test") === null) document.title = "Dismissed";
    window.print();
    for (const href of ["data:text/plain,fixture", URL.createObjectURL(new Blob(["fixture"]))]) {
        const a = document.createElement("a");
        a.download = "fixture.txt";
        a.href = href;
        a.click();
    }
    document.title += ":" + typeof WebAssembly + ":" + typeof window.webkit?.messageHandlers?.mesh;
</script>"""


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        self.server.requests.append(path)
        self.send_response(302 if path == "/redirect" else 200)
        if path == "/redirect":
            self.send_header("Location", OTHER + "/")
        mime = {"/binary": "application/octet-stream", "/pdf": "application/pdf"}.get(path, "text/html")
        self.send_header("Content-Type", mime)
        if path in ("/attachment", "/direct"):
            self.send_header("Content-Disposition", 'Attachment; filename="fixture.html"')
        if path == "/inline":
            self.send_header("Content-Disposition", "inline")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def wait(check, description):
    end = time.monotonic() + 8
    loop = GLib.MainContext.default()
    while time.monotonic() < end:
        loop.iteration(False)
        assert not any(isinstance(w, Gtk.Dialog) and w.get_visible()
                       for w in Gtk.Window.list_toplevels()), "Unexpected dialog"
        if check():
            return
        time.sleep(.004)
    raise AssertionError(description)


def exercise(server):
    peers, modes = [], []

    def local_route(generation, host, third_party, first_port, **_):
        assert host in (AHMIA[1], "other." + AHMIA[1]) and first_port == 80
        owner, peer = socket.socketpair()
        owner.setblocking(False)
        peers.append(peer)
        modes.append(third_party)
        peer.sendall(b"R")
        return owner, f"http://127.0.0.1:{server.server_port}"

    tabs = web.WebTabs(quick=True)
    page = tabs.current()
    tabs.gate.detach(page)
    page.network("a" * 24, True, False)
    assert not page.toggle.get_sensitive() and not page.third.get_sensitive()
    assert not page.allow_scripts and not page.third_party
    folder = Path.home() / "Downloads"
    folder.mkdir(exist_ok=True)
    assert not list(folder.iterdir())

    def loaded(title):
        return (page.site and not page.pending and not page.site.is_loading()
                and page.site.get_title() == title)

    def check_context(view):
        context = view.get_context()
        assert context.is_ephemeral() and context.get_sandbox_enabled()
        assert not view.get_settings().get_allow_top_navigation_to_data_urls()
        assert not view.get_settings().get_disable_web_security()
        assert view.drag_dest_get_target_list() is None
        assert not list(folder.iterdir())

    try:
        with patch.object(web, "site_route", local_route):
            page.open(BASE + "/inline")
            wait(lambda: loaded("Restricted"), "inline page")
            check_context(page.site)
            assert page.toggle.get_sensitive() and not page.third.get_sensitive()
            assert not page.site.get_settings().get_enable_javascript()
            print("PASS  ordinary inline page, sandbox and default restrictions", flush=True)

            for path in ("/attachment", "/binary", "/pdf"):
                page.open(BASE + path)
                wait(lambda: path in server.requests and not page.site.is_loading()
                     and page.notice.get_visible(), path)
                assert "downloads are blocked" in page.notice.get_text(), page.notice.get_text()
                assert page.site.get_title() == "Restricted"
                assert not list(folder.iterdir())
            print("PASS  HTML attachment, binary file and PDF blocked", flush=True)

            # Exercise the WebContext backstop independently of navigation.
            finished, destinations = [], []
            def started(_, item):
                item.connect("created-destination", lambda *_: destinations.append(True))
                item.connect("finished", lambda *_: finished.append(True))
            page.site.get_context().connect("download-started", started)
            download = page.site.download_uri(BASE + "/direct")
            wait(lambda: finished, "download cancellation")
            assert not destinations and not download.get_destination() and not download.get_received_data_length()
            assert not list(folder.iterdir())
            print("PASS  WebKit download cancelled before receiving data or creating a file", flush=True)

            page.open(BASE + "/")
            wait(lambda: loaded("Restricted") and page.site.get_uri() == BASE + "/", "page after block")
            previous = page.site
            page.toggle.set_active(True)
            title = "Dismissed:undefined:undefined"
            wait(lambda: loaded(title), "script controls and dialogs")
            check_context(page.site)
            assert page.site != previous and page.scripts and not page.third_party and not modes[-1]
            assert page.site.get_settings().get_enable_javascript()
            assert page.third.get_sensitive()
            page.third.set_active(True)
            wait(lambda: loaded(title), "third-party permission")
            assert modes[-1] and page.scripts and page.third_party
            check_context(page.site)
            print("PASS  script opt-in, dialog suppression, blob and data links, no web bridge", flush=True)

            child = tabs.add(source=page, initial=BASE + "/")
            tabs.gate.detach(child)
            assert not child.allow_scripts and not child.third_party
            tabs.remove(child)
            page.open(BASE + "/redirect")
            wait(lambda: loaded("Restricted") and page.site.get_uri() == OTHER + "/", "redirect")
            assert not page.allow_scripts and not page.third_party and not modes[-1]
            check_context(page.site)
            print("PASS  new tab and cross-host redirect discard permissions", flush=True)
    finally:
        page.close()
        for peer in peers:
            peer.close()


with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as fixture:
    fixture.requests = []
    threading.Thread(target=fixture.serve_forever, daemon=True).start()
    try:
        exercise(fixture)
    finally:
        fixture.shutdown()
