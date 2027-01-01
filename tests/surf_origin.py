"""Serve deterministic, public test data on loopback for a disposable onion service."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import time

BULK = bytes(range(256)) * 4096
BODY = b"""<!doctype html><meta charset="utf-8"><title>MeshTor journey</title>
<h1>MeshTor session test</h1>
<p>This is a disposable page for checking links, buttons, text and transfers.</p>
<input id="draft"><button id="check" onclick="this.textContent='clicked'">Check</button>
<a id="next" href="/two">Next page</a>
<form action="/saved" method="post">
<input name="value"><button id="save">Save test value</button></form>
<button id="more" onclick="fetch('/data').then(r=>r.text()).then(t=>this.textContent=t)">More</button>
<script>window.addEventListener('pageshow', e => document.body.dataset.restored=Number(e.persisted))</script>"""
# A fixed, non-cacheable subresource makes an unnecessary repeat load measurable.
FIRST = BODY + b'<img src="/slow.svg" alt="Delayed shape">'
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50"><circle cx="25" cy="25" r="25"/></svg>'


class Origin(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        # The service can finish writing long before a slow Tor stream drains.
        self.connection.settimeout(75)

    def log_message(self, *_):
        pass

    def do_POST(self):
        value = b"value=sample"
        if (self.path != "/saved" or self.headers.get("Content-Length") != str(len(value))
                or self.rfile.read(len(value)) != value):
            self.send_error(400)
            return
        # No cache header here. The method alone must prevent restoration.
        self.reply("text/html", BODY + b'<p id="saved">Saved</p>', None)

    def do_GET(self):
        pages = {"/": FIRST, "/two": BODY, "/fresh": FIRST}
        content_type = "text/html"
        policy = "no-store"
        if self.path in pages:
            body = pages[self.path]
            if self.path != "/fresh":
                policy = "private, max-age=0, must-revalidate"
        elif self.path == "/slow.svg":
            time.sleep(1)
            content_type, body = "image/svg+xml", SVG
        elif self.path == "/bulk":
            content_type, body = "application/octet-stream", BULK
        elif self.path == "/data":
            content_type, body = "text/plain", b"loaded"
        else:
            self.send_error(404)
            return
        self.reply(content_type, body, policy)

    def reply(self, content_type, body, policy):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if policy:
            self.send_header("Cache-Control", policy)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("Payload SHA256", sha256(BULK).hexdigest(), flush=True)
    with ThreadingHTTPServer(("127.0.0.1", 19768), Origin) as server:
        server.serve_forever()
