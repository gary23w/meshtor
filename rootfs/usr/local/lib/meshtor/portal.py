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
import studio
import cabinet
import desktop_print
import stacks
from hub import BAD_DATA, Hub

STATIC = Path(__file__).resolve().parent / "browser"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/studio.js": ("studio.js", "text/javascript"), "/studio.css": ("studio.css", "text/css"),
         "/workshop.js": ("workshop.js", "text/javascript"), "/workshop.css": ("workshop.css", "text/css"),
         "/collection.js": ("collection.js", "text/javascript"),
         "/bulletins.js": ("bulletins.js", "text/javascript"),
         "/bulletins.css": ("bulletins.css", "text/css"),
         "/display.ttf": ("../../../share/fonts/meshtor/ChakraPetch-Bold.ttf", "font/ttf"),
         "/labels.ttf": ("../../../share/fonts/meshtor/Rajdhani-SemiBold.ttf", "font/ttf"),
         "/sites.json": ("sites.json", "application/json"),
         "/theme.css": ("theme.css", "text/css"), "/mark.png": ("mark.png", "image/png")}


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
        # Leave capacity for the desktop, Chat and ordinary status requests.
        self.gate_waiters = threading.BoundedSemaphore(4)
        self.selected = stacks.selection()
        self.studio = studio.read(self.selected)
        self.drawer = cabinet.read()
        self.revision = 0
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"

    def sync_design(self):
        selected = stacks.selection()
        if selected[0] != self.selected[0]:
            self.selected = selected
            self.studio = studio.read(selected)
            self.revision += 1
        return selected[1]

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
        if self.path == "/studio.js":
            data = data.replace(b"__PRINT_CATALOG__", pages.wire(studio.catalog()).encode())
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
                if data.get("wait") is True and self.server.gate_waiters.acquire(False):
                    try:
                        status = self.server.hub.wait_browser_gate()
                    finally:
                        self.server.gate_waiters.release()
                    return self.json(status)
                status = self.server.hub.browser_gate()
                if data.get("appearance") is True:
                    # A hidden local page still needs to notice a change
                    # to the visible browser's theme. No directory data.
                    theme = appearance.read()
                    status.update(theme=theme, loom=appearance.browser_look(theme), access=appearance.access(),
                                  revision=self.server.revision, design=stacks.selection()[0])
                return self.json(status)
            if data["action"] == "indicator":
                return self.json(self.server.hub.indicator())
            if data["action"] == "chat-directory":
                return self.json(self.server.hub.chat_directory())
            if data["action"] == "private-choices":
                hub = self.server.hub
                with hub.lock:
                    pages.require(hub.mode == "private" and hub.active == "global")
                    saved = [[k, r.get("alias") or r["name"]] for k, r in hub.records.items()
                             if k in hub.saved and k != "global" and "owner" not in r]
                    return self.json(dict(generation=hub.generation, saved=saved, storage=hub.storage))
            if data["action"] in ("select-stack", "forget-stack"):
                hub = self.server.hub
                with hub.lock:
                    self.server.sync_design()
                    pages.require(data.get("generation") == hub.generation and
                                  data.get("previous") == self.server.selected[0],
                                  "Settings changed. Open Settings again.")
                    try:
                        if data["action"] == "select-stack":
                            stacks.select(data["id"])
                        else:
                            pages.require(not any(stacks.offered(r.get("doc")) == data["id"]
                                                  for r in hub.records.values()),
                                          "Stop sharing this design before removing it.")
                            stacks.forget(data["id"])
                        self.server.sync_design()
                    except ValueError as err:
                        raise pages.Problem(str(err)) from None
                    except OSError:
                        raise pages.Problem("Could not save local designs.") from None
                return self.json({})
            if data["action"] == "state":
                hub = self.server.hub
                with hub.lock:
                    design = self.server.sync_design()
                    plugins = design.get("plugins", {})
                    cards = {key: plugins[key] for key in ("challenge", "gallery") if key in plugins}
                    if "front" in design:
                        cards["front"] = design["front"]
                    if hub.active != "global":
                        cards.update(cabinet.cards(hub.effective_doc()))
                    front = self.server.drawer["home"] if hub.active == "global" else hub.record.get("front")
                    pin = self.server.drawer["pin"]
                    result = dict(hub.state(), studio=self.server.studio, revision=self.server.revision,
                                  localLook=hub.record.get("look", ""), localFront=front,
                                  clubPin=self.server.drawer["badges"].get(pin, ""),
                                  cards=cards, stacks=stacks.menu(), stamps=plugins.get("stamps"))
                theme = appearance.read()
                return self.json(dict(result, theme=theme, loom=appearance.browser_look(theme), access=appearance.access(),
                                      themes=list(appearance.CHOICES.items())))
            if data["action"] in ("open-drawer", "drawer", "desktop-print"):
                hub = self.server.hub
                with hub.lock:
                    design = self.server.sync_design()
                    pages.require(data.get("generation") == hub.generation, "Internet changed. Open Studio again.")
                    if data["action"] != "open-drawer":
                        pages.require(data.get("revision") == self.server.revision,
                                      "Another tab changed your choices. Close and reopen Studio.")
                        try:
                            if data["action"] == "desktop-print":
                                desktop_print.save(data["item"])
                            else:
                                pages.require(data.get("slot") != "home" or hub.active == "global")
                                self.server.drawer = cabinet.change(self.server.drawer, data, hub.effective_doc(),
                                                                    design.get("plugins", {}).get("challenge"))
                        except (ValueError, KeyError, TypeError):
                            raise pages.Problem("Check the name, challenge or collection limit. Nothing was saved.") from None
                        except OSError:
                            return self.json({"error": "Local storage unavailable."}, 500)
                        self.server.revision += 1
                    result = dict(drawer=self.server.drawer, desktop=desktop_print.read(),
                                  revision=self.server.revision)
                return self.json(result)
            if data["action"] == "studio":
                hub = self.server.hub
                with hub.lock:
                    self.server.sync_design()
                    pages.require(data.get("generation") == hub.generation and
                                  data.get("revision") == self.server.revision,
                                  "Settings changed in another tab. Reopen Studio.")
                    try:
                        self.server.studio = studio.save(self.server.studio, data, self.server.selected)
                    except ValueError:
                        raise pages.Problem("Check your print and stamp choices.") from None
                    except OSError:
                        return self.json({"error": "Could not save your local style."}, 500)
                    self.server.revision += 1
                return self.json({})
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
    hub = Hub(mode, tfc="meshtor.tfc" in args)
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
