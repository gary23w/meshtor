"""Opt-in public copies over direct Global links. No browser history or disk."""
import base64
import json
import math
import os
import time
import zlib
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from editions import Edition, digest, safe_text
import library
import pages
import webassets
from subscriptions import Subscriptions
from pages import require, wire

PREFIX = '["global1",'
DOMAIN = "meshtor-global-publication-v1"
BLOCK = 16 * 1024
TEXT = 512 * 1024
IMAGE = 1024 * 1024
LIFE = 3600


def constrained():
    try:
        with Path("/proc/meminfo").open() as f:
            free = next(int(s.split()[1]) for s in f if s.startswith("MemAvailable:"))
        cpus = len(os.sched_getaffinity(0))
        return free < 384 * 1024 or cpus < 2 or os.getloadavg()[0] > 2 * cpus
    except (OSError, AttributeError, ValueError, StopIteration):
        return True


def manifest(data, signer=None, revision=None):
    require(data.get("public") is True, "Confirm that this material is public.")
    assets = None
    if "files" in data:
        require("body" not in data and "image" not in data)
        root = webassets.origin(data["origin"])
        blobs = webassets.decode(data["files"])
        if "expectedToken" in data:
            require(data["expectedToken"] == webassets.token(root, blobs),
                    "Site pack does not match its publisher header.")
        assets = dict(origin=root, sizes=list(map(len, blobs)))
        if revision is not None:
            assets["revision"] = revision
        text = ("Public website images for " + root).encode()
        png = b"".join(blobs)
        tuple(webassets.split(assets, png))
    else:
        require(type(data["body"]) is str)
        text = safe_text(data["body"].replace("\r\n", "\n")).encode()
        require(text.strip() and len(text) <= TEXT, "Enter up to 512 KiB of public text.")
        image = data.get("image", "")
        require(type(image) is str and len(image) <= 4 * math.ceil(IMAGE / 3))
        png = base64.b64decode(image, validate=True)
        if png:
            require(len(png) <= IMAGE, "Use a static PNG no larger than 1 MiB.")
            library.check("cover.png", png)
    # A new key unless this publisher explicitly offered updates. Relays
    # only forward signed manifests and never need the publishing key.
    signer = signer or Ed25519PrivateKey.generate()
    raw = text + png
    parts = [raw[i:i + BLOCK] for i in range(0, len(raw), BLOCK)]
    meta = dict(title=pages.text(data["title"], 80), pub=pages.encode(signer.public_key().public_bytes_raw()),
                expires=int(time.time()) + LIFE, size=len(raw), text=len(text), hashes=list(map(digest, parts)))
    if assets:
        meta["assets"] = assets
    signature = pages.encode(signer.sign(wire([DOMAIN, meta]).encode()))
    return [meta, signature], parts


def verify(item):
    require(type(item) is list and len(item) == 2)
    meta, signature = item
    required = {"title", "pub", "expires", "size", "text", "hashes"}
    require(type(meta) is dict and set(meta) in (required, required | {"assets"}))
    pages.text(meta["title"], 80)
    require(type(meta["expires"]) is int and time.time() < meta["expires"] <= time.time() + LIFE + 30)
    size, text, hashes = meta["size"], meta["text"], meta["hashes"]
    require(type(size) is int and type(text) is int and 0 < text <= TEXT and 0 <= size - text <= IMAGE)
    if "assets" in meta:
        webassets.metadata(meta["assets"], size - text)
    require(type(hashes) is list and len(hashes) == math.ceil(size / BLOCK))
    require(all(type(h) is str and len(h) == 64 and bytes.fromhex(h).hex() == h for h in hashes))
    pages.verify(pages.decode(meta["pub"]), DOMAIN, meta, signature)
    return digest(wire(item).encode())


class Board(Edition):
    """The network carries only public offers, requested blocks and withdrawals."""
    protocol = "global1"
    block_size = BLOCK
    max_frame = 22 * 1024
    duration = 150

    def __init__(self):
        self.listings = {}
        self.checked = {}
        self.item = None
        self.announced = {}
        self.next_check = 0
        self.window, self.quota, self.limit = 4, 16, 24
        self.epoch, self.sent = 0, 0
        self.spent = {}
        # Smoothed verified block turnaround for the current neighbors only.
        # No pack identifiers, browsing inputs, persistent state or wire fields.
        self.turnaround = {}
        self.link_costs = {}
        self.publisher = self.account = None
        self.subscriptions = Subscriptions()
        super().__init__()

    def reset(self, meta=None):
        super().reset(meta)
        self.item = None
        self.until = 0
        self.uploaded = 0
        self.image_token = None

    def select(self, key, item, now):
        self.reset(dict(item[0], source=""))
        self.key, self.item = key, item
        self.until = now + min(LIFE, self.meta["expires"] - time.time())
        self.refresh_offers(now)

    def refresh_offers(self, now):
        self.listings = {p: entry for p, entry in self.listings.items()
                         if entry[2] > now and entry[1][0]["expires"] > time.time()}
        self.offers = {p: expiry for p, (key, _, expiry) in self.listings.items() if key == self.key}

    def status(self):
        now = time.monotonic()
        self.refresh_offers(now)
        active = super().status()
        options = {}
        for key, item, _ in self.listings.values():
            meta = item[0]
            if key == self.key:
                continue
            option = options.setdefault(key, dict(id=key, title=meta["title"], total=meta["size"],
                                                 origin=meta.get("assets", {}).get("origin"),
                                                 updates="revision" in meta.get("assets", {}),
                                                 image=meta["size"] > meta["text"], sources=0))
            option["sources"] += 1
        if active:
            active.update(uploaded=self.uploaded, expires=self.meta["expires"],
                          origin=self.meta.get("assets", {}).get("origin"), imageToken=self.image_token,
                          image=self.complete and "assets" not in self.meta and self.meta["size"] > self.meta["text"])
        return dict(items=list(options.values()), current=active, reduced=self.window < 8,
                    subscriptions=self.subscriptions.status(now))

    def change_public(self, data):
        self.expire()
        now = time.monotonic()
        self.refresh_offers(now)
        action = data["action"]
        if action in ("global-subscribe", "global-unsubscribe", "global-saved"):
            return self.subscriptions.change(data, self.listings, now)
        if action == "global-publish":
            require(not self.meta, "Clear the open page before publishing.")
            publisher = None
            if "files" in data and data.get("updates") is True:
                root = webassets.origin(data["origin"])
                if self.publisher and self.publisher[0] == root and now < self.publisher[3]:
                    _, signer, last, until = self.publisher
                else:
                    signer, last, until = Ed25519PrivateKey.generate(), 0, now + LIFE
                publisher = root, signer, last+1, until
                item, parts = manifest(data, signer, last+1)
            else:
                item, parts = manifest(data)
            self.select(verify(item), item, now)
            self.blocks = dict(enumerate(parts))
            self.advance()
            require(self.complete)
            self.publisher = publisher
            self.sharing = True
            return {}
        key = data["id"]
        if action == "global-fetch":
            require(not self.meta, "Clear the open page first.")
            item = next((v for k, v, _ in self.listings.values() if k == key), None)
            require(item, "This page is no longer offered.")
            self.select(key, item, now)
        require(self.meta and self.key == key, "This page is no longer open.")
        if action == "global-clear":
            self.reset()
        elif action == "global-pause":
            self.sync = False
            self.pending.clear()
            self.late.clear()
        elif action == "global-image":
            require(self.complete and "assets" not in self.meta and self.meta["size"] > self.meta["text"])
            image = b"".join(self.blocks[i] for i in range(self.cursor))[self.meta["text"]:]
            return dict(id=key, image=base64.b64encode(image).decode())
        elif action == "global-images":
            require(self.complete and self.image_token and "assets" in self.meta)
            images = b"".join(self.blocks[i] for i in range(self.cursor))[self.meta["text"]:]
            assets = self.meta["assets"]
            return dict(id=key, origin=assets["origin"], expires=self.meta["expires"],
                        files=[base64.b64encode(png).decode() for png in webassets.split(assets, images)])
        else:
            command = {"global-fetch": "sync", "global-resume": "sync",
                       "global-read": "read-copy", "global-share": "share"}.get(action)
            require(command and (command != "sync" or not self.complete))
            return self.change("global", False, dict(data, action=command))
        return {}

    def advance(self):
        # Only a contiguous prefix of independently verified pieces can be
        # displayed. Never interpret the text as HTML or navigate its links.
        try:
            end = self.meta["text"]
            while self.cursor in self.blocks:
                start = self.cursor * BLOCK
                raw = self.blocks[self.cursor]
                self.cursor += 1
                if start < end:
                    part = raw[:end - start]
                    self.prefix += safe_text(self.decoder.decode(part, final=start + len(part) == end))
            if self.complete and self.meta["size"] > end:
                data = b"".join(self.blocks[i] for i in range(self.cursor))[end:]
                if "assets" in self.meta:
                    assets = self.meta["assets"]
                    require(self.prefix == "Public website images for " + assets["origin"])
                    self.image_token = webassets.token(assets["origin"], webassets.split(assets, data))
                else:
                    library.check("cover.png", data)
        except ValueError:
            self.discard()
            self.bad_text = True

    def receive_public(self, stream, peer, payload, now):
        if peer not in stream.capable or len(payload) > self.max_frame or not payload.startswith(PREFIX):
            return
        self.expire()
        protocol, kind, key, *fields = json.loads(payload)
        require(protocol == self.protocol and type(key) is str and len(key) == 64)
        if kind == "offer" and len(fields) == 1:
            # Limit expensive signature checks even if a stranger floods us.
            require(now >= self.checked.get(peer, 0))
            self.checked[peer] = now + 2
            require(len(payload) <= 8192 and verify(fields[0]) == key)
            self.listings[peer] = (key, fields[0], now + 48)
        elif kind in ("here", "gone") and not fields:
            old = self.listings.get(peer)
            if old and old[0] == key:
                if kind == "gone":
                    del self.listings[peer]
                else:
                    self.listings[peer] = (key, old[1], now + 48)
        elif (kind == "piece" and len(fields) == 3 and self.subscriptions.worker and
              self.subscriptions.piece(key, peer, *fields, now)):
            return
        elif self.meta and key == self.key:
            if kind == "get" and len(fields) == 2:
                self.serve(stream, peer, *fields, now)
            elif kind == "piece" and len(fields) == 3 and self.fetching:
                self.piece(peer, *fields, now)

    def serve(self, room, peer, tag, indexes, now):
        if now - self.epoch >= 10:
            self.epoch, self.sent = now, 0
        require(type(indexes) is list and self.sent + len(indexes) <= self.limit)
        super().serve(room, peer, tag, indexes, now)
        self.sent += len(indexes)
        self.uploaded += sum(len(self.blocks[i]) for i in indexes)

    def post(self, room, peer, *fields):
        if fields[0] == "piece":
            # Independent frames. Never compress user's browsing or secrets.
            _, key, tag, i, data = fields
            if i * BLOCK < self.meta["text"]:
                encoded = zlib.compress(self.blocks[i], 2)
                if len(encoded) + 64 < len(self.blocks[i]):
                    fields = ("piece", key, tag, i, "~" + base64.b64encode(encoded).decode())
        super().post(room, peer, *fields)

    def piece(self, peer, tag, i, payload, now):
        require(type(i) is int and i in self.pending and type(tag) is str)
        require(self.pending[i][:2] == (peer, tag) or self.late.get(i, ())[:2] == (peer, tag))
        if type(payload) is str and payload.startswith("~"):
            try:
                decoder = zlib.decompressobj()
                raw = decoder.decompress(base64.b64decode(payload[1:], validate=True), BLOCK + 1)
                require(len(raw) <= BLOCK and decoder.eof and not decoder.unused_data)
                payload = base64.b64encode(raw).decode()
            except (ValueError, zlib.error):
                self.cancel(peer, float("inf"))
                return
        super().piece(peer, tag, i, payload, now)
        if i in self.blocks and peer in self.speeds:
            sample = self.speeds[peer]
            old = self.estimate(peer, now, sample)
            self.turnaround[peer] = (old * .75 + sample * .25, now)

    def estimate(self, peer, now, fallback=1.5):
        sample = self.turnaround.get(peer)
        if sample and 0 <= now - sample[1] < 90:
            return sample[0]
        return fallback

    def seconds(self, peer, now):
        # A good echo cannot erase slow verified transfers. A deteriorating
        # link, however, should outweigh an old, fast block immediately.
        link = self.link_costs.get(peer)
        blocks = self.speeds.get(peer, self.estimate(peer, now, link or 1.5))
        return max(link or 0, blocks)

    def ready(self, peer, now):
        return (self.failed.get(peer, 0) <= now
                and self.spent.get(peer, (0, 0))[1] < self.quota - 4
                and math.isfinite(self.seconds(peer, now)))

    def recover_tail(self, now):
        # Global may already have measurements before the first block.
        # Give a silent source's unfinished batch one early second chance,
        # including a stalled first screen. Normal attempt and byte caps apply.
        if self.rescued or not self.pending:
            return
        waiting = {}
        for i in sorted(self.pending):
            peer, _, start = self.pending[i]
            waiting.setdefault(peer, start)
        for peer, start in waiting.items():
            if peer not in self.offers:
                continue
            if self.account:
                count = sum(p == peer for p, _, _ in self.pending.values())
                if self.account.remaining < count * BLOCK:
                    continue
            last = max(start, self.response.get(peer, (0, start))[1])
            stalled = self.link_costs.get(peer) == math.inf
            if now - last < (.75 if stalled else 1.5):
                continue
            alternatives = [self.seconds(p, now) for p in self.offers
                            if p != peer and self.ready(p, now)
                            and (p not in waiting or self.response.get(p, (0, 0))[1] > last)
                            and (stalled or p in self.response or p in self.link_costs
                                 or p in self.turnaround)]
            if not alternatives or (not stalled and now - last < 2.5 * min(alternatives)):
                continue
            if self.rescue(peer, now):
                return

    def schedule(self, available, missing, now):
        # Prefer a responsive neighbor for the first screen. Share larger
        # requests across at most three, accounting for queued work and lag.
        busy = {p: 0 for p in available}
        for peer, _, _ in self.pending.values():
            if peer in busy:
                busy[peer] += 1
        ready = [p for p in available if self.ready(p, now)]
        # Estimate queue drain time. An empty queue on a very slow source
        # should not win the final batch over a responsive neighbor.
        ready.sort(key=lambda p: self.seconds(p, now) * (1 + busy[p]))
        proven = [p for p in ready if p in self.response]
        if proven and len(missing) <= self.window:
            best = min(self.seconds(p, now) for p in proven)
            cutoff = max(.25, 1.75 * best)
            ready = [p for p in ready if self.seconds(p, now) <= cutoff]
            if not ready:
                return []
        limit = 2 if self.window < 8 else 3
        if len(self.meta["hashes"]) <= 4:
            limit = 1
        if len(self.offers) <= limit:
            return ready
        # A refill must count sources still serving previous requests.
        # Let a larger window drain when the device becomes constrained.
        active = {p for p in busy if busy[p]}
        if len(active) > limit:
            return []
        idle = [p for p in ready if p not in active]
        chosen = active.union(idle[:limit - len(active)])
        return [p for p in ready if p in chosen]

    def allowance(self, peer, now, requested):
        since, sent = self.spent.get(peer, (now, 0))
        count = max(0, min(requested, self.quota - 4 - sent))
        if len(self.offers) > 1 and len(self.meta["hashes"]) > 4:
            count = min(count, 2 if peer not in self.response else 4)
            # Use a small probe for slower suppliers. Keep a fallback when
            # the best peer runs out of quota, leaves, or stops responding.
            others = [self.seconds(p, now) for p in self.offers if p != peer and
                      p in self.response and self.ready(p, now)]
            if others and self.seconds(peer, now) > max(.25, 2 * min(others)):
                busy = sum(job[0] == peer for job in self.pending.values())
                count = min(count, max(0, 1-busy))
        if self.account:
            # Reserve a full block for each request, including retries,
            # before sending it. Partial final blocks round up.
            count = min(count, self.account.remaining // BLOCK)
            self.account.remaining -= count * BLOCK
        self.spent[peer] = since, sent + count
        return count

    def tick(self, room, now):
        self.expire()
        if self.publisher and now >= self.publisher[3]:
            self.publisher = None
        capable = room.capable
        self.link_costs = getattr(room, "link_costs", {})
        for peer, (_, seen) in list(self.turnaround.items()):
            if peer not in capable or now - seen >= 90:
                del self.turnaround[peer]
        for table in (self.checked, self.listings, self.announced, self.spent, self.budget):
            for peer in table.keys() - capable:
                del table[peer]
        self.refresh_offers(now)
        if self.meta and now >= self.next_check:
            self.next_check = now + 5
            self.window, self.quota, self.limit = (4, 16, 24) if constrained() else (8, 48, 72)
        for peer, (key, full, ping) in list(self.announced.items()):
            if not self.sharing or key != self.key:
                self.post(room, peer, "gone", key)
                del self.announced[peer]
        if self.sharing and self.complete:
            for peer in capable:
                prior = self.announced.get(peer)
                if not prior or now - prior[1] >= 75:
                    self.post(room, peer, "offer", self.key, self.item)
                    self.announced[peer] = self.key, now, now
                elif now - prior[2] >= 18:
                    self.post(room, peer, "here", self.key)
                    self.announced[peer] = self.key, prior[1], now
        if self.fetching:
            # Grow a large transfer only after multiple direct providers
            # have returned verified blocks. Still at most three providers.
            if self.quota == 48:
                proven = len(self.offers.keys() & self.response.keys())
                self.window = 12 if proven >= 2 and len(self.meta["hashes"]) >= 16 else 8
            else:
                self.window = 4
            # Reserve bandwidth while the local browser is busy. Let all
            # outstanding blocks finish and keep verified providers ranked.
            if getattr(room, "web_busy", False) is True:
                self.window = min(self.window, 2 if self.account else 4)
            self.spent = {p: s for p, s in self.spent.items() if now - s[0] < 11}
            super().tick(room, now)
        self.subscriptions.tick(self, room, now)
