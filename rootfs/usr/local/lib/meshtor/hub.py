"""One selected Internet per desktop. The transport owns all network I/O."""
import json
import re
import secrets
import select
import socket
import threading
import time
from contextlib import suppress

import bulletins
import editions
import library
import networks
import pages
import public_mesh
from pages import Problem, require, wire

CONTROL = "/run/meshtor/control"
BAD_DATA = (ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError)


class Stream:
    def __init__(self, control, request):
        self.sock = socket.socket(socket.AF_UNIX)
        self.buffer = b""
        self.peers = set()
        self.capable = set()
        self.relays = set()
        self.link_costs = {}
        self.web_busy = False
        self.ready = False
        try:
            self.sock.settimeout(1)
            self.sock.connect(str(control))
            self.sock.sendall((request + "\n").encode())
        except OSError:
            self.sock.close()
            raise

    def close(self):
        self.sock.close()

    def lines(self):
        if select.select([self.sock], [], [], 0)[0]:
            packet = self.sock.recv(65536)
            if not packet:
                raise ConnectionError
            self.buffer += packet
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            fields = line.decode().split("\t", 3)
            if fields[0] == "READY":
                self.ready = True
            elif fields[0] == "PEERS":
                pairs = [item.partition(":") for item in fields[1].split()]
                self.peers = {peer for peer, _, _ in pairs}
                self.capable = {peer for peer, _, flag in pairs if flag in ("1", "2")}
                self.relays = {peer for peer, _, flag in pairs if flag == "2"}
                # A complete, optional snapshot from the local FIND socket.
                # Older daemons omit it. Never carry samples across disconnects.
                self.link_costs = {}
                self.web_busy = len(fields) == 4 and fields[3] == "reduced"
                if len(fields) >= 3:
                    for item in fields[2].split():
                        peer, _, ms = item.partition(":")
                        if peer in self.capable and re.fullmatch("[0-9]{1,5}", ms):
                            self.link_costs[peer] = int(ms) / 1000 or float("inf")
            elif fields[0] == "IN":
                yield fields[1:]
            elif fields[0] in ("PRIVATE", "INVALID"):
                raise ConnectionError
        if len(self.buffer) > 50000:
            raise ConnectionError

    def post(self, target, payload):
        self.sock.sendall(f"1\t{target}\t{payload}\n".encode())


class Hub:
    def __init__(self, mode, control=CONTROL):
        self.mode, self.control = mode, control
        self.offline = mode == "offline"
        self.base = {"global": pages.GLOBAL, "private": pages.PRIVATE, "offline": pages.LOCAL}[mode]
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.records = {}
        self.warning = ""
        self.storage = networks.available() and control == CONTROL
        if self.storage:
            try:
                self.records = pages.load(self.offline)
            except (OSError, *BAD_DATA):
                self.warning = "Saved profiles could not be read. Saving is disabled."
                self.storage = False
        self.saved = set(self.records)
        self.records.setdefault("global", {})
        self.active = "global"
        self.ads = {}
        self.relay = public_mesh.Relay()
        self.forwarded = {}
        self.next_forward = self.next_share = 0
        self.zone = self.public = self.room = self.current_zone = self.view = None
        self.last_ad = self.last_ask = self.retry = self.received = 0
        self.generation = secrets.token_hex(12)
        self.challenges = {}
        self.requests = {}
        self.edition = editions.Edition()
        self.collection = library.Library()
        self.board = bulletins.Board()

    @property
    def record(self):
        return self.records[self.active]

    @property
    def owner(self):
        return "owner" in self.record

    def effective_doc(self):
        if self.active == "global":
            return dict(self.base, title=self.record.get("alias") or self.base["title"],
                        intro=self.record.get("intro") or self.base["intro"],
                        color=self.record.get("color", self.base["color"]))
        return self.record.get("doc") if self.owner else self.view

    def web(self):
        return not self.offline and self.record.get("web", self.active == "global")

    def routes(self):
        doc = self.effective_doc()
        mode = "global" if self.mode == self.active == "global" else "web"
        route = mode + "@" + self.generation if self.web() else "closed"
        scope = (self.generation, self.web(), tuple(sorted(doc["pages"])) if doc else (), mode)
        if self.zone and self.current_zone == scope:
            return
        try:
            if not self.zone:
                self.zone = Stream(self.control, "ZONE")
            names = [pages.HOME, *scope[2]] if doc else []
            self.zone.sock.sendall((" ".join([route, *names]) + "\n").encode())
            if self.zone.sock.recv(3, socket.MSG_WAITALL) != b"OK\n":
                raise ConnectionError
            self.current_zone = scope
        except OSError:
            self.drop("zone")
            self.current_zone = None

    def drop(self, name):
        stream = getattr(self, name)
        if stream:
            stream.close()
            setattr(self, name, None)
        if name in ("public", "room"):
            self.board = bulletins.Board()
        if name == "room":
            self.view = None
            self.last_ask = 0
            self.requests.clear()
            self.challenges.clear()
            self.edition = editions.Edition()
            self.collection = library.Library()

    def close(self):
        with self.lock:
            for channel in ("room", "public", "zone"):
                self.drop(channel)

    def switch(self, key):
        require(key in self.records, "That Internet has left the directory.")
        self.drop("room")
        self.active = key
        self.generation = secrets.token_hex(12)
        self.retry = self.last_ad = 0
        self.routes()

    def remember_listing(self, key, ad):
        if key in self.records or (key not in self.ads and len(self.ads) >= 96):
            return
        old = self.ads.get(key)
        if not old or (ad["expires"], not ad["via"]) > (old["expires"], not old.get("via")):
            self.ads[key] = ad

    def receive_listing(self, payload, wall, now):
        # Preserve the original limit for older, one-extra-link permissions.
        wider = payload.startswith(("share1 ", "via1 "))
        raw = payload.split(" ", 1)[1] if wider else payload
        key, ad = pages.read_listing(raw, wall, wider=wider)
        self.remember_listing(key, dict(ad, via=payload.startswith("via1 ")))
        if (payload.startswith("share1 ") and len(self.public.peers) > 1
                and now >= self.next_forward and key not in self.forwarded and len(self.forwarded) < 32):
            self.next_forward = now + 2
            self.forwarded[key] = ad["expires"]
            self.public.post("*", "via1 " + raw)

    def directory_tick(self, now):
        # Only the owner can renew a listing's signed expiration.
        wall = time.time()
        self.ads = {k: v for k, v in self.ads.items() if wall < v["expires"] <= wall + 90}
        self.forwarded = {k: end for k, end in self.forwarded.items() if wall < end <= wall + 90}
        if self.mode != "global":
            return
        if not self.public:
            self.public = Stream(self.control, "FIND")
        old = self.public.peers
        enabled = self.active == "global" and self.web()
        for peer, direct, payload in self.public.lines():
            if direct == "2":
                with suppress(*BAD_DATA):
                    self.relay.publish(self.public, peer, payload, wall, now)
            elif direct == "1" and payload.startswith(public_mesh.PREFIX):
                with suppress(*BAD_DATA):
                    result = self.relay.receive(self.public, peer, payload, wall, now)
                    if result:
                        self.remember_listing(*result)
            elif direct == "1" and enabled:
                with suppress(*BAD_DATA):
                    self.board.receive_public(self.public, peer, payload, now)
            elif direct == "0":
                with suppress(*BAD_DATA):
                    self.receive_listing(payload, wall, now)
        if enabled:
            self.board.tick(self.public, now)
        if self.owner and self.record["listed"] and self.room and self.room.ready and self.public.peers:
            if self.public.peers - old or now - self.last_ad >= 22:
                self.public.post("*", pages.listing(self.record, wall))
                if self.record.get("mesh"):
                    self.relay.advertise(self.public, self.record, wall, now)
                self.last_ad = now

    def connect(self):
        secret = self.record["secret"]
        if self.offline:
            command = "LOCAL " + secret if self.owner else "PEER " + secret + " " + self.record["host"]
        else:
            command = ("PUBLISH " if self.owner else "VISIT ") + secret
        self.room = Stream(self.control, "ROOM\n" + command)

    def receive(self, peer, payload, now):
        if not self.offline and payload.startswith(library.PREFIX):
            self.collection.receive(self.record, self.room, peer, payload, now)
            return
        if not self.offline and payload.startswith(editions.PREFIX):
            self.edition.receive(self.record, self.room, peer, payload, now)
            return
        if self.owner:
            require(len(payload) <= 120 and now - self.requests.get(peer, 0) >= 1)
            kind, nonce, *known = json.loads(payload)
            require(not known or (not self.offline and len(known) == 1 and type(known[0]) is str
                                  and re.fullmatch("[0-9a-f]{64}", known[0])))
            require(kind == "get" and isinstance(nonce, str) and re.fullmatch("[0-9a-f]{32}", nonce))
            self.requests[peer] = now
            response = pages.signed(self.record, "front-v1", [nonce, self.record["doc"]])
            self.room.post(peer, response)
            if not self.offline:
                self.edition.announce(self.record, self.room, peer, nonce)
                self.collection.announce(self.record, self.room, peer, nonce, *known)
        else:
            body, signature = json.loads(payload)
            nonce, doc = body
            require(peer in self.challenges and nonce == self.challenges[peer])
            pub = pages.details(self.record["token"])["pub"]
            pages.verify(pub, "front-v1", body, signature)
            pages.document(doc)
            require(not self.view or doc["version"] >= self.view["version"])
            del self.challenges[peer]
            self.view = doc
            self.record["name"] = doc["title"]
            self.received = now

    def room_tick(self, now):
        if self.active == "global" or now < self.retry:
            return
        if not self.room:
            self.connect()
        old = self.room.peers
        for peer, direct, payload in self.room.lines():
            if direct == "1":
                with suppress(*BAD_DATA):
                    self.receive(peer, payload, now)
        peers = self.room.peers
        self.requests = {p: t for p, t in self.requests.items() if p in peers}
        if not self.offline:
            self.edition.tick(self.room, now)
            self.collection.tick(self.room, now)
        if self.owner:
            return
        if not peers or now - self.received > 45:
            self.view = None
        # A new member should not restart every in-flight request.
        due = now - self.last_ask >= 10
        targets = peers if due else peers - old
        if due and peers:
            self.last_ask = now
        ledgers = (self.challenges, self.edition.challenges, self.collection.challenges)
        for pending in ledgers:
            for p in pending.keys() - peers:
                del pending[p]
        for peer in targets:
            nonce = secrets.token_hex(16)
            for pending in ledgers:
                pending[peer] = nonce
            self.room.post(peer, wire(["get", nonce, *self.collection.known(peer)]))

    def tick(self):
        with self.lock:
            now = time.monotonic()
            if self.zone and select.select([self.zone.sock], [], [], 0)[0]:
                self.drop("zone")
            try:
                self.room_tick(now)
            except OSError:
                self.drop("room")
                self.retry = now + 2
            try:
                self.directory_tick(now)
            except OSError:
                self.drop("public")
            self.routes()

    def browser_gate(self):
        """A native address bar needs the route generation, never the directory."""
        with self.lock:
            allowed = self.web()
            live = bool(allowed and self.zone and self.current_zone
                        and self.current_zone[:2] == (self.generation, True))
            return dict(generation=self.generation, web=live, waiting=allowed and not live)

    def indicator(self):
        """Desktop badge only. Never include network names, IDs, addresses or pages."""
        with self.lock:
            group = self.public if self.active == "global" else self.room
            ready = bool(self.zone and self.current_zone and self.current_zone[0] == self.generation)
            return dict(connected=ready, web=ready and self.web(), local=self.offline,
                        private=self.active != "global", peers=len(group.peers) if group else 0)

    def chat_directory(self):
        """Small local snapshot for Chat. No keys, page contents or public files."""
        with self.lock:
            owned = []
            for k, r in self.records.items():
                if k == "global":
                    continue
                data = pages.details(r["token"])
                owned.append(dict(id=k, name=r.get("alias") or r["name"], owner="owner" in r,
                                  locked=data["locked"], saved=k in self.saved))
            listings = [dict(id=k, name=a["name"], locked=a["locked"], via=a.get("via", False))
                        for k, a in self.ads.items()
                        if k not in self.records and a["expires"] > time.time()]
            return dict(mode=self.mode, active=self.active, generation=self.generation,
                        listed=self.record.get("listed", False), mesh=self.record.get("mesh", False),
                        records=owned, directory=listings)

    def state(self):
        with self.lock:
            doc = self.effective_doc()
            start = self.record.get("start", pages.HOME)
            directory = self.chat_directory()
            return dict(mode=self.mode, base=self.base["title"], active=self.active, owner=self.owner,
                        title=self.record.get("alias") or self.record.get("name") or self.base["title"],
                        alias=self.record.get("alias", ""), saved=self.active in self.saved,
                        start=start if doc and start in doc["pages"] else pages.HOME,
                        generation=self.generation, listed=self.record.get("listed", False),
                        mesh=directory["mesh"],
                        locked=self.active != "global" and pages.details(self.record["token"])["locked"],
                        web=self.web(), doc=doc, storage=self.storage, warning=self.warning,
                        connected=bool(self.zone), ready=bool(self.room and self.room.ready),
                        peers=len(self.room.peers) if self.room else 0,
                        globalPeers=len(self.public.peers) if self.public else 0,
                        records=directory["records"], directory=directory["directory"], edition=self.edition.status(),
                        board=self.board.status() if self.active == self.mode == "global" and self.web() else None,
                        collection=self.collection.status())

    def persist(self, key, record):
        require(self.storage, "Saving requires an encrypted installation.")
        try:
            pages.store(key, record, self.offline)
        except OSError:
            raise Problem("Encrypted storage unavailable. No changes saved.") from None

    def change(self, data):
        with self.lock:
            action = data["action"]
            require(data.get("generation") == self.generation, "Another window switched Internets. Refresh first.")
            key = self.active
            record = self.record.copy()
            if action == "share-listing":
                require(self.mode == "global" and self.owner and record.get("listed")
                        and data.get("id") == key, "Host a listed Global Internet first.")
                require(self.public and self.public.peers and self.room and self.room.ready,
                        "Wait for hosting and a Global peer to connect.")
                now = time.monotonic()
                require(now >= self.next_share, "Wait 75 seconds between wider listings.")
                try:
                    self.public.post("*", "share1 " + pages.listing(record, time.time(), wider=True))
                except OSError:
                    raise Problem("Listing unavailable. Wait for Global to reconnect.") from None
                self.next_share = now + 75
                return {}
            if isinstance(action, str) and action.startswith("global-"):
                require(key == self.mode == "global" and self.web() and self.public and self.public.ready,
                        "Wait for Global or enable web access.")
                result = self.board.change_public(data)
                if action not in ("global-read", "global-image", "global-images", "global-saved"):
                    self.wake.set()
                return result
            if isinstance(action, str) and action.startswith("library-"):
                require(key != "global" and not self.offline, "Choose a Tor Internet first.")
                op = action.removeprefix("library-")
                result = self.collection.change(key, self.owner, dict(data, action=op))
                if op not in ("view", "package"):
                    self.wake.set()
                return result
            if action in editions.ACTIONS:
                require(key != "global" and not self.offline, "Choose a Tor Internet first.")
                result = self.edition.change(key, self.owner, data)
                if action != "read-copy":
                    self.wake.set()
                return result
            if action in ("create", "join"):
                require(len(self.records) < 32, "Forget an Internet to make space.")
                if action == "create":
                    require(not data.get("listed") or self.mode == "global", "Listing requires Global.")
                    new = pages.create(data["title"], data["color"], data.get("listed") is True,
                                       self.offline, data.get("password", ""))
                else:
                    if data.get("id"):
                        ad = self.ads.get(data["id"])
                        require(ad and ad["expires"] > time.time(), "Listing expired.")
                        token = ad["token"]
                    else:
                        token = data["token"].strip()
                    new = pages.join(token, data.get("password", ""), data.get("address", ""),
                                     self.offline, self.control != CONTROL)
                target = pages.details(new["token"])["id"]
                require(target not in self.records, "Already in My Internets. Select it there.")
                if data.get("save") is True:
                    self.persist(target, new)
                    self.saved.add(target)
                self.records[target] = new
                self.ads.pop(target, None)
                self.switch(target)
            elif action == "switch":
                self.switch(data["id"])
            elif action == "invite":
                require(self.owner)
                return {"token": record["token"]}
            elif action == "forget":
                require(key != "global" and data["id"] == key)
                if key in self.saved:
                    self.persist(key, None)
                    self.saved.remove(key)
                self.switch("global")
                del self.records[key]
            else:
                if action in ("edit", "put", "remove"):
                    require(self.owner, "Only the owner can publish.")
                    doc = record["doc"].copy()
                    doc["version"] += 1
                    doc["pages"] = doc["pages"].copy()
                    if action == "edit":
                        doc.update(title=data["title"], intro=data["intro"], color=data["color"])
                        record.update(name=doc["title"], listed=self.mode == "global" and data.get("listed") is True)
                        record["mesh"] = record["listed"] and (not self.record["listed"]
                            or self.record.get("mesh", False) or data.get("mesh") is True)
                        self.last_ad = 0
                    elif action == "remove":
                        del doc["pages"][data["name"]]
                    else:
                        pages.valid_page(data["name"])
                        doc["pages"][data["name"]] = {"label": data["label"], "body": data["body"]}
                    record["doc"] = pages.document(doc)
                elif action == "preferences":
                    start = data.get("start", pages.HOME)
                    require(start == pages.HOME or start in (self.effective_doc() or {}).get("pages", {}))
                    record.update(start=start, alias=pages.text(data.get("alias", ""), 48, True),
                                  web=not self.offline and data.get("web") is True)
                    if key == "global":
                        require(data["color"] in pages.COLORS)
                        record.update(color=data["color"], intro=pages.text(data.get("intro", ""), 320, True))
                elif action == "save":
                    self.persist(key, record if data["save"] is True else None)
                    if data["save"] is True:
                        self.saved.add(key)
                    else:
                        self.saved.discard(key)
                else:
                    raise Problem("Unknown action.")
                if action != "save" and key in self.saved:
                    self.persist(key, record)
                old_web = self.web()
                self.records[key] = record
                if old_web != self.web():
                    # Revoke pending opens even if access is restored between polls.
                    self.generation = secrets.token_hex(12)
                    self.edition = editions.Edition()
                    self.collection = library.Library()
                    self.board = bulletins.Board()
                self.routes()
            return {}
