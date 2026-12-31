"""Local MeshTor start page. No external assets, cookies or request logs."""
import json
import secrets
import select
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import appearance
import pages
from hub import BAD_DATA, Hub

STATIC = Path(__file__).resolve().parent / "browser"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/collection.js": ("collection.js", "text/javascript"),
         "/bulletins.js": ("bulletins.js", "text/javascript"),
         "/bulletins.css": ("bulletins.css", "text/css"),
         "/display.ttf": ("../../../share/fonts/meshtor/ChakraPetch-Bold.ttf", "font/ttf"),
         "/labels.ttf": ("../../../share/fonts/meshtor/Rajdhani-SemiBold.ttf", "font/ttf"),
         "/globe.js": ("globe.js", "text/javascript"), "/sites.json": ("sites.json", "application/json"),
         "/theme.css": ("theme.css", "text/css"), "/mark.svg": ("mark.svg", "image/svg+xml")}


def addresses():
    try:
        data = subprocess.check_output(["/usr/sbin/ip", "-j", "-4", "address", "show", "up"],
                                       timeout=2, stderr=subprocess.DEVNULL)
        return [a["local"] for device in json.loads(data) for a in device.get("addr_info", [])
                if a.get("scope") in ("global", "link")][:6]
    except (OSError, subprocess.SubprocessError, *BAD_DATA):
        return []


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 16
    slots = threading.BoundedSemaphore(20)

    def __init__(self, hub, port=9173):
        self.hub = hub
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"

    def process_request(self, request, client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, *args):
        pass


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def reply(self, code, data=b"", mime="text/plain"):
        self.send_response_only(code)
        for k, v in {
            "Cache-Control": "no-store, max-age=0", "Content-Type": mime + "; charset=utf-8",
            "Content-Length": str(len(data)), "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
            "Cross-Origin-Opener-Policy": "same-origin", "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'none'; connect-src 'self'; "
            "font-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'; object-src 'none'"
        }.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def json(self, data, code=200):
        self.reply(code, pages.wire(data).encode(), "application/json")

    def valid(self):
        return (self.headers.get_all("Host") == [self.server.host]
                and "Transfer-Encoding" not in self.headers and self.client_address[0] == "127.0.0.1")

    def do_GET(self):
        if not self.valid() or self.path not in FILES:
            return self.reply(404)
        name, mime = FILES[self.path]
        data = (STATIC / name).read_bytes()
        if self.path == "/":
            data = data.replace(b"__REQUEST_KEY__", self.server.token.encode())
            # Paint the saved palette before the first state request completes.
            data = data.replace(b"<body>", f'<body data-theme="{appearance.read()}">'.encode())
        self.reply(200, data, mime)

    def do_POST(self):
        if not (self.valid() and self.path in ("/api", "/publish", "/collection", "/public-page")
                and self.headers.get_all("Origin") == ["http://" + self.server.host]
                and self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
                and self.headers.get_all("Content-Type") == ["application/json"]
                and self.headers.get_all("X-MeshTor") == [self.server.token]
                and len(self.headers.get_all("Content-Length", [])) == 1):
            return self.reply(403)
        try:
            size = int(self.headers["Content-Length"])
            limit = {"/publish": 1600000, "/collection": 11500000, "/public-page": 2600000}.get(self.path, 8192)
            if not 1 <= size <= limit:
                return self.reply(413)
            data = json.loads(self.rfile.read(size))
            if self.path != {"publish": "/publish", "library-publish": "/collection",
                             "global-publish": "/public-page"}.get(data["action"], "/api"):
                return self.reply(400)
            if data["action"] == "browser-gate":
                return self.json(self.server.hub.browser_gate())
            if data["action"] == "indicator":
                return self.json(self.server.hub.indicator())
            if data["action"] == "chat-directory":
                return self.json(self.server.hub.chat_directory())
            if data["action"] == "state":
                return self.json(dict(self.server.hub.state(), theme=appearance.read(),
                                      themes=list(appearance.CHOICES.items())))
            if data["action"] == "appearance":
                try:
                    appearance.write(data["theme"])
                except OSError:
                    return self.json({"error": "Could not save the desktop theme."}, 500)
                return self.json({"theme": appearance.read()})
            if data["action"] == "addresses":
                return self.json({"ips": addresses() if self.server.hub.offline else []})
            self.json(self.server.hub.change(data))
        except pages.Problem as err:
            self.json({"error": str(err)}, 400)
        except BAD_DATA:
            self.json({"error": "Check the invitation and other fields."}, 400)


def main():
    args = Path("/proc/cmdline").read_text().split()
    mode = "offline" if "meshtor.offline" in args else "private" if "meshtor.private" in args else "global"
    hub = Hub(mode)
    with LocalServer(hub) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            while True:
                hub.tick()
                # Block on incoming pieces while transferring, instead of
                # continuously polling the desktop during an idle publication.
                room = hub.room
                updating = hub.board.subscriptions.worker is not None
                if hub.public and (hub.board.fetching or hub.board.sharing or updating):
                    room = hub.public
                if room and (updating or any(s.fetching or s.sharing for s in (hub.edition, hub.collection, hub.board))):
                    try:
                        select.select([room.sock], [], [], .25)
                    except (OSError, ValueError):
                        pass  # Another portal thread closed the old room.
                else:
                    hub.wake.wait(.25)
                hub.wake.clear()
        finally:
            hub.close()


if __name__ == "__main__":
    main()
