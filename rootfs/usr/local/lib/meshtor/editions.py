"""Opt-in, RAM-only reading copies. No browser request or response enters this protocol."""
import base64
import codecs
from hashlib import sha256
import json
import math
import re
import secrets
import time
import zlib

from shelf import encode_block, decode_block

import destinations
import pages
from pages import require, wire

BLOCK = 8192
LIMIT = 32 * BLOCK
LIFETIME = 3600
DOMAIN = "reading-v1"
PREFIX = '["reading1",'
ACTIONS = ("publish", "withdraw", "sync", "share", "read-copy", "discard")


def digest(raw):
    return sha256(raw).hexdigest()


def source(value):
    if value == "":
        return value
    require(isinstance(value, str) and len(value) <= 512 and value.isascii()
            and not any(c in value for c in "?#") and destinations.address(value) == value,
            "Use a public HTTPS or onion URL without credentials, query or fragment.")
    return value


def safe_text(value):
    require(all(c.isprintable() or c in "\n\t" for c in value),
            "Use plain text without control characters.")
    return value


def validate(meta, network):
    require(type(meta) is dict and set(meta) == {"network", "title", "source", "expires", "size", "hashes"})
    require(meta["network"] == network)
    pages.text(meta["title"], 80)
    source(meta["source"])
    require(type(meta["expires"]) is int and time.time() < meta["expires"] <= time.time() + LIFETIME + 30)
    size, hashes = meta["size"], meta["hashes"]
    require(type(size) is int and 1 <= size <= LIMIT and type(hashes) is list
            and len(hashes) == math.ceil(size / BLOCK))
    require(all(type(h) is str and re.fullmatch("[a-f0-9]{64}", h) for h in hashes))


class Edition:
    """One object per room lifetime. Bind the index to the owner's fresh front-page challenge."""
    protocol, domain = "reading1", DOMAIN
    block_size, window, quota = BLOCK, 16, 48
    max_frame = 12000
    duration = 60
    validate = staticmethod(validate)

    def post(self, room, peer, *fields):
        room.post(peer, wire([self.protocol, *fields]))

    def __init__(self):
        self.challenges = {}
        self.revision = 0
        self.until = 0
        self.budget = {}
        self.reset()

    def reset(self, meta=None):
        self.meta = meta
        self.key = digest(wire([self.revision, meta]).encode()) if meta else None
        self.offers = {}
        self.advertised = {}
        self.discard()

    def discard(self):
        self.sync = self.sharing = False
        self.blocks = {}
        self.prefix = ""
        self.cursor = 0
        self.decoder = codecs.getincrementaldecoder("utf-8")()
        self.pending = {}
        self.speeds = {}
        self.response = {}
        self.late = {}
        self.rescued = False
        self.failed = {}
        self.used = set()
        self.advertised.clear()
        self.deadline = 0
        self.attempts = {}
        self.bad_text = False

    @property
    def complete(self):
        return bool(self.meta and self.cursor == len(self.meta["hashes"]))

    @property
    def fetching(self):
        return self.sync and not self.complete and not self.bad_text

    def expire(self):
        if self.meta and (time.time() >= self.meta["expires"] or time.monotonic() >= self.until):
            self.reset()

    def status(self):
        self.expire()
        if not self.meta:
            return None
        return dict(id=self.key, title=self.meta["title"], source=self.meta["source"],
                    total=self.meta["size"], received=sum(map(len, self.blocks.values())),
                    prefix=len(self.prefix), complete=self.complete, sync=self.sync,
                    sharing=self.sharing, sources=len(self.offers), contributors=len(self.used),
                    invalid=self.bad_text, paused=bool(self.deadline and not self.sync))

    def change(self, network, owner, data):
        self.expire()
        action = data["action"]
        if action == "publish":
            require(isinstance(data.get("body"), str))
            require(owner and data.get("public") is True, "Confirm that the text is public.")
            text = safe_text(data["body"].replace("\r\n", "\n"))
            raw = text.encode()
            require(text.strip() and len(raw) <= LIMIT, "Use 1 to 262144 bytes of public text.")
            parts = [raw[i:i+BLOCK] for i in range(0, len(raw), BLOCK)]
            meta = dict(network=network, title=pages.text(data["title"], 80),
                        source=source(data.get("source", "")), expires=int(time.time()) + LIFETIME,
                        size=len(raw), hashes=list(map(digest, parts)))
            self.revision = max(self.revision + 1, int(time.time() * 1000))
            self.reset(meta)
            self.until = time.monotonic() + LIFETIME
            self.blocks = dict(enumerate(parts))
            self.prefix, self.cursor = text, len(parts)
            self.sharing = True
            return {}
        require(self.meta and data["id"] == self.key, "Reading copy changed. Refresh first.")
        if action == "read-copy":
            # Do not send the prefix in routine state responses.
            offset = data.get("offset", 0)
            require(type(offset) is int and 0 <= offset <= len(self.prefix))
            return dict(id=self.key, text=self.prefix[offset:], prefix=len(self.prefix), complete=self.complete)
        if action == "withdraw":
            require(owner)
            self.revision += 1
            self.reset()
            return {}
        require(not owner)
        if action == "sync":
            require(not self.bad_text)
            if not self.sync:
                self.sync = True
                self.deadline = time.monotonic() + self.duration
                self.failed.clear()
                self.attempts.clear()
                self.late.clear()
                self.rescued = False
        elif action == "discard":
            self.discard()
        elif action == "share":
            require(self.complete and type(data["enabled"]) is bool)
            self.sharing = data["enabled"]
            self.advertised.clear()
        else:
            raise pages.Problem("Unknown action.")
        return {}

    def announce(self, record, room, peer, nonce):
        self.expire()
        if self.revision:
            body = [nonce, self.revision, self.meta]
            self.post(room, peer, "index", json.loads(pages.signed(record, self.domain, body)))

    def index(self, record, peer, message, now):
        body, sig = message
        nonce, revision, meta = body
        require(peer in self.challenges and nonce == self.challenges[peer])
        identity = pages.details(record["token"])
        pages.verify(identity["pub"], self.domain, body, sig)
        require(type(revision) is int and self.revision <= revision < 2**64)
        if meta is not None:
            self.validate(meta, identity["id"])
        del self.challenges[peer]
        if revision == self.revision:
            require(meta == self.meta)
        else:
            self.revision = revision
            self.reset(meta)
        if meta:
            self.until = now + min(LIFETIME, meta["expires"] - time.time())
            self.offers[peer] = now + 32

    def serve(self, room, peer, tag, indexes, now):
        require(self.sharing and self.complete and type(tag) is str and re.fullmatch("[0-9a-f]{16}", tag))
        require(type(indexes) is list and 1 <= len(indexes) <= 4
                and all(type(i) is int and i in self.blocks for i in indexes)
                and len(set(indexes)) == len(indexes))
        # Cap amplification even across re-publications.
        since, sent = self.budget.get(peer, (now, 0))
        if now - since >= 10:
            since, sent = now, 0
        require(sent + len(indexes) <= self.quota)
        self.budget[peer] = (since, sent + len(indexes))
        for i in indexes:
            # Explicit reading copies and signed page text only. Library
            # bundles already select compression separately per asset.
            if self.protocol == "reading1" or i * self.block_size < self.meta.get("text", 0):
                data = encode_block(self.blocks[i])
            else:
                data = base64.b64encode(self.blocks[i]).decode()
            self.post(room, peer, "piece", self.key, tag, i, data)

    def cancel(self, peer, until):
        self.failed[peer] = until
        self.pending = {i: p for i, p in self.pending.items() if p[0] != peer}

    def piece(self, peer, tag, i, payload, now):
        require(type(i) is int and i in self.pending)
        task = self.pending[i]
        if task[:2] != (peer, tag):
            # A late original can still win. Both answers need verification.
            require(i in self.late and self.late[i][:2] == (peer, tag))
            task = self.late[i]
        started = task[2]
        try:
            require(type(payload) is str and len(payload) <= 4 * math.ceil(self.block_size / 3))
            part = decode_block(payload, min(self.block_size, self.meta["size"] - self.block_size*i))
            require(digest(part) == self.meta["hashes"][i])
        except (ValueError, zlib.error):
            self.cancel(peer, float("inf"))
            return
        # Only reuse immutable bytes verified against this exact manifest.
        # A truncated final block must also have the advertised length.
        for index, expected in enumerate(self.meta["hashes"]):
            if (expected == self.meta["hashes"][i] and
                    len(part) == min(self.block_size, self.meta["size"] - self.block_size*index)):
                self.pending.pop(index, None)
                self.late.pop(index, None)
                self.blocks[index] = part
        # Only verified progress can renew the inactivity timer. The
        # signed expiry, upload budget and per-piece attempts still apply.
        self.deadline = min(self.until, now + self.duration)
        self.used.add(peer)
        elapsed = max(.01, now - started)
        self.response[peer] = (min(elapsed, self.response.get(peer, (elapsed, now))[0]), now)
        self.speeds[peer] = .75 * self.speeds.get(peer, elapsed) + .25 * elapsed
        if self.cursor not in self.blocks:
            return
        self.advance()

    def advance(self):
        # An incomplete multibyte character at the block boundary waits for its tail.
        try:
            while self.cursor in self.blocks:
                raw = self.blocks[self.cursor]
                self.cursor += 1
                self.prefix += safe_text(self.decoder.decode(raw, final=self.complete))
        except ValueError:
            self.discard()
            self.bad_text = True

    def receive(self, record, room, peer, payload, now):
        self.expire()
        require(peer in room.peers and len(payload) <= self.max_frame)
        protocol, kind, key, *fields = json.loads(payload)
        require(protocol == self.protocol)
        if kind == "index":
            require("owner" not in record and not fields)
            self.index(record, peer, key, now)
            return
        require(self.meta and key == self.key)
        if kind == "have" and not fields and "owner" not in record:
            self.offers[peer] = now + 18
        elif kind == "get" and len(fields) == 2:
            self.serve(room, peer, *fields, now)
        elif kind == "piece" and len(fields) == 3:
            self.piece(peer, *fields, now)

    def recover_tail(self, now):
        # One bounded second chance per sync. Reassign only a silent
        # source's missing pieces, to a proven provider with an empty queue.
        if self.rescued or not self.pending or len(self.blocks) + len(self.pending) < len(self.meta["hashes"]):
            return
        busy = {job[0] for job in self.pending.values()}
        spare = [self.response[p][0] for p in self.offers if p not in busy
                 and p in self.response and self.failed.get(p, 0) <= now]
        if not spare:
            return
        first = min(spare)
        for i in sorted(self.pending):
            peer, _, start = self.pending[i]
            if now - start < max(1.25, 2 * first):
                continue
            if now - self.response.get(peer, (0, start))[1] < max(.75, first):
                continue
            if self.rescue(peer, now):
                return

    def rescue(self, peer, now):
        batch = {j: job for j, job in self.pending.items() if job[0] == peer}
        if len(batch) > 8 or any(self.attempts.get(j, 0) != 1 for j in batch):
            return False
        self.rescued = True
        self.late = batch
        self.cancel(peer, now + 6)
        return True

    def seconds(self, peer, now):
        return self.speeds.get(peer, 1.5)

    def schedule(self, available, missing, now):
        return available[:1 if len(self.meta["hashes"]) <= 4 else 3]

    def allowance(self, peer, now, requested):
        return requested

    def tick(self, room, now):
        self.expire()
        if not self.meta:
            return
        for table in (self.budget, self.advertised, self.speeds, self.response, self.failed):
            for peer in table.keys() - room.peers:
                del table[peer]
        if self.sharing:
            for peer in room.peers:
                if now >= self.advertised.get(peer, 0):
                    self.post(room, peer, "have", self.key)
                    self.advertised[peer] = now + 6
        self.offers = {p: end for p, end in self.offers.items() if p in room.peers and now < end}
        if not self.fetching:
            return
        if now >= self.deadline:
            self.sync = False
            self.pending.clear()
            return
        self.recover_tail(now)
        for peer, _, start in list(self.pending.values()):
            # A full 24 KiB block needs at least four seconds on a steady
            # link. Allow for framing and competing traffic in its queue.
            timeout = max(3 + min(self.block_size, self.meta["size"]) / 4400,
                          min(10, 3 * self.speeds.get(peer, 2)))
            progress = max(start, self.response.get(peer, (0, start))[1])
            if peer not in self.offers or now - progress > timeout:
                self.cancel(peer, now + 6)
        available = [p for p in self.offers if self.failed.get(p, 0) <= now]
        available.sort(key=lambda p: (self.rescued and p not in self.response, self.speeds.get(p, 1.5)))
        hashes = self.meta["hashes"]
        requested = {(hashes[i], min(self.block_size, self.meta["size"] - i*self.block_size))
                     for i in self.pending}
        missing = []
        for i, expected in enumerate(hashes):
            identity = (expected, min(self.block_size, self.meta["size"] - i*self.block_size))
            if i not in self.blocks and identity not in requested:
                missing.append(i)
                requested.add(identity)
        # Never let timeouts cause unlimited requests. Resume is explicit.
        if any(self.attempts.get(i, 0) >= 3 for i in missing):
            self.sync = False
            self.pending.clear()
            return
        # Fill the window without one round trip per four blocks. Avoid
        # splitting tiny copies. Give the fastest source the contiguous head
        # and refill its window as soon as it proves it can deliver.
        providers = self.schedule(available, missing, now)
        space = self.window - len(self.pending)
        for turn in range(4):
            for peer in providers:
                if not missing or space <= 0:
                    return
                if (turn and peer != providers[0]
                        and self.seconds(peer, now) > 2 * self.seconds(providers[0], now)):
                    continue
                count = self.allowance(peer, now, min(space, 4, len(missing)))
                if not count:
                    continue
                batch, missing = missing[:count], missing[count:]
                tag = secrets.token_hex(8)
                self.post(room, peer, "get", self.key, tag, batch)
                space -= len(batch)
                for i in batch:
                    self.attempts[i] = self.attempts.get(i, 0) + 1
                    self.pending[i] = (peer, tag, now)
