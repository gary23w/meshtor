"""Read-only, explicitly selected file snapshots for a private MeshTor group."""
import base64
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import time
import unicodedata
import zlib

MEMORY = 16 * 1024 * 1024
LIMIT = 1024 * 1024 * 1024
CHUNK = 24 * 1024
WINDOW = 4
SPAN = WINDOW * CHUNK
# Leave space for text, acknowledgements and heartbeats in the 24-entry
# writer queue and the room's 128-frame / 5 s receive allowance.
INTERVAL = .22
# Negotiated readers can replenish a four-window pipeline only as data
# arrives. Never use transfer progress to change the underlying link mode.
FLOW_INTERVAL = .060
MAX_AHEAD = 4
# Older flow readers and the publisher burst bucket stay at four windows.
# A longer path can carry more in transit without delivering a larger burst.
PIPELINE = 8
RETRY = 15
ALL = "*"


def safe_name(name):
    return (isinstance(name, str) and 1 <= len(name.encode("utf-8")) <= 180
            and name == name.strip() and not name.startswith((".", "-"))
            and all(c not in "/\\:" and unicodedata.category(c)[0] != "C" for c in name))


def valid_id(fid):
    return isinstance(fid, str) and bool(re.fullmatch("[0-9a-f]{24}", fid))


def encode_block(chunk):
    # Each stream contains only the selected file bytes. No shared dictionary.
    packed = zlib.compress(chunk, 2)
    if len(packed) + 64 < len(chunk):
        return "~" + base64.b64encode(packed).decode("ascii")
    return base64.b64encode(chunk).decode("ascii")


def decode_block(body, size):
    packed = body.startswith("~")
    raw = base64.b64decode(body[1:] if packed else body, validate=True)
    if packed:
        reader = zlib.decompressobj()
        raw = reader.decompress(raw, size + 1)
        if not reader.eof or reader.unused_data or reader.unconsumed_tail:
            raise ValueError("Invalid compressed file block")
    if len(raw) != size:
        raise ValueError("Invalid file block size")
    return raw


class FileSource:
    """One pinned read-only descriptor and one digest per request window."""

    def __init__(self, file, size):
        self.file = file
        self.size = size
        self.hashes = []

    def window(self, start):
        data = os.pread(self.file.fileno(), min(SPAN, self.size - start), start)
        if hashlib.sha256(data).digest() != self.hashes[start // SPAN]:
            raise ValueError("The shared file changed.")
        return data


class Shelf:
    """Requests name only an opaque ID. Paths never come from the network."""

    def __init__(self, send, notify, schedule=None, *, wait_offline=False):
        self.wait_offline = wait_offline
        self.schedule = schedule
        self.send = send
        self.notify = notify
        self.local = {}
        self.offers = {}
        self.pending = None
        self.rate = {}
        self.streams = {}

    def publish(self, path, audience):
        steps = self.publish_steps(path, audience)
        while True:
            try:
                next(steps)
            except StopIteration as result:
                return result.value

    def publish_steps(self, path, audience):
        """Yield between reads so the desktop can keep handling chat."""
        path = Path(path)
        if not safe_name(path.name):
            raise ValueError("Use a short, visible file name without special characters.")
        if len(self.local) >= 12:
            raise ValueError("Unshare a file first. The maximum is 12.")
        remaining = MEMORY - sum(len(v[1]) for v in self.local.values() if isinstance(v[1], bytes))
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        f = os.fdopen(fd, "rb")
        try:
            st = os.fstat(fd)
            size = st.st_size
            if not stat.S_ISREG(st.st_mode) or not 0 < size <= LIMIT:
                raise ValueError("Share ordinary, nonempty files up to 1 GiB each.")
            digest = hashlib.sha256()
            if size <= remaining:
                data = f.read(size)
                if len(data) != size:
                    raise ValueError("The file changed while being read.")
                digest.update(data)
            else:
                data = FileSource(f, size)
                for pos in range(0, size, SPAN):
                    block = f.read(min(SPAN, size - pos))
                    if len(block) != min(SPAN, size - pos):
                        raise ValueError("The file changed while being read.")
                    data.hashes.append(hashlib.sha256(block).digest())
                    digest.update(block)
                    if len(data.hashes) % 12 == 0:
                        yield pos + len(block)
            end = os.fstat(fd)
            if (end.st_size, end.st_ctime_ns) != (size, st.st_ctime_ns):
                raise ValueError("The file changed while being read.")
            if len(self.local) >= 12:
                raise ValueError("Unshare a file first. The maximum is 12.")
            fid = secrets.token_hex(12)
            offer = dict(t="offer", id=fid, name=path.name, size=size, sha=digest.hexdigest())
            if self.schedule:
                offer["flow"] = 1
                offer["lead"] = PIPELINE
            self.local[fid] = (audience, data, offer)
            if isinstance(data, FileSource):
                f = None  # The offer now owns the descriptor.
        finally:
            if f is not None:
                f.close()
        self.send(audience, offer)
        return fid

    def unshare(self, fid):
        audience, data, _ = self.local.pop(fid)
        if isinstance(data, FileSource):
            data.file.close()
        for peer, stream in list(self.streams.items()):
            if stream["id"] == fid:
                del self.streams[peer]
        self.send(audience, dict(t="remove", id=fid))

    def sync(self, new, online):
        for peer in new:
            for audience, _, offer in self.local.values():
                if audience in (ALL, peer):
                    self.send(peer, offer)
        for key in list(self.offers):
            if key[0] not in online:
                self.offers.pop(key)
        for peer in list(self.rate):
            if peer not in online:
                self.rate.pop(peer)
                self.streams.pop(peer, None)
        p = self.pending
        if p and self.wait_offline:
            # Count stalls only while the original sender is reachable. The
            # open window owns a single user-requested partial download.
            now = time.monotonic()
            if p["key"][0] not in online:
                p.setdefault("offline_since", now)
            elif "offline_since" in p:
                p["updated"] += now - p.pop("offline_since")
        if p and not p["paused"] and p["key"] not in self.offers:
            p["paused"] = True
            p["epoch"] += 1
            self.notify("Peer offline. Waiting for the same file to return.")

    def request(self, key, destination):
        if self.pending:
            raise ValueError("A download is in progress.")
        if Path(destination).exists():
            raise ValueError("Choose a new file name. Existing files are never replaced.")
        meta = self.offers[key].copy()
        output = None
        if meta["size"] > MEMORY:
            folder = Path(destination).parent
            space = os.statvfs(folder)
            if space.f_bavail * space.f_frsize < meta["size"] + 32 * 1024**2:
                raise ValueError("Choose a destination with more free space.")
            output = tempfile.NamedTemporaryFile(dir=folder, prefix=".meshtor-", suffix=".part")
        now = time.monotonic()
        self.pending = dict(key=key, path=Path(destination), buf=bytearray(), output=output,
                            meta=meta, updated=now, started=now, digest=hashlib.sha256(),
                            received=0, asked=0, paused=False, epoch=0, waiting=False, ahead=1,
                            proof="", last_get=None, lead=MAX_AHEAD, cap=MAX_AHEAD)
        # One additional ordinary request can travel while the first reply
        # is crossing Tor. It spends the original publisher budget. Faster
        # replenishment still requires a receipt from the same file.
        if self.schedule and meta["flow"] and meta["size"] > SPAN:
            self.pending["ahead"] = 2
        self._more()

    def _more(self):
        p = self.pending
        if (not p or p["paused"] or p["waiting"] or p["asked"] >= p["meta"]["size"]
                or p["asked"] - p["received"] > (p["ahead"] - 1) * SPAN):
            return
        now = time.monotonic()
        flow = self.schedule and p["meta"]["flow"]
        opening = p["ahead"] == 2 and p["asked"] == SPAN and not p["received"]
        interval = FLOW_INTERVAL if flow and (p["proof"] or opening) else INTERVAL
        wait = p["last_get"] + interval - now if p["last_get"] is not None else 0
        if self.schedule and wait > 0:
            epoch = p["epoch"]
            p["waiting"] = True
            def resume():
                if self.pending is p and epoch == p["epoch"]:
                    p["waiting"] = False
                    self._more()
            self.schedule(int(wait * 1000) + 1, resume)
            return
        peer, fid = p["key"]
        p["last_get"] = now
        p["retried"] = now
        offset = p["asked"]
        p["asked"] += SPAN
        request = dict(t="get", id=fid, offset=offset)
        if flow:
            request["flow"] = p["proof"]
            if offset < p["received"] and not p["proof"]:
                request["skip"] = (p["received"] - offset) // CHUNK
        if self.send(peer, request) is False:
            p["asked"] = offset
        elif flow and p["ahead"] > 1:
            # Fill available slots even if the next block takes a full RTT.
            self._more()

    def _resume(self, p):
        p["epoch"] += 1
        p["waiting"] = p["paused"] = False
        p["asked"] = p["received"] // SPAN * SPAN
        p["ahead"] = 1
        p["proof"] = ""
        p["lead"] = p["cap"] = MAX_AHEAD
        p.pop("first_reply", None)
        self._more()

    def cancel(self, reason):
        if self.pending and self.pending["output"]:
            try:
                self.pending["output"].close()
            except OSError:
                reason = "Could not close the partial download. Check the destination."
        self.pending = None
        self.notify(reason)

    def expire(self):
        p = self.pending
        if not p:
            return
        now = time.monotonic()
        if "offline_since" in p:
            return
        if now - p["updated"] > 180:
            self.cancel("Transfer timed out. Partial download discarded.")
        elif not p["paused"] and now - max(p["updated"], p["retried"]) > RETRY:
            self._resume(p)

    @staticmethod
    def _tune(p, offset, now):
        # The first two requests overlap. Compare their first blocks to
        # estimate how many windows can travel in one request round trip.
        # A slow stream already keeps the writer busy at the original depth.
        if offset == 0 and not p["epoch"]:
            p["first_reply"] = now
        elif offset == SPAN and "first_reply" in p:
            rtt = p["first_reply"] - p["started"]
            span = max(FLOW_INTERVAL, now - p["first_reply"])
            if span <= .18 and 0 < rtt < 1.5:
                p["cap"] = min(PIPELINE, max(MAX_AHEAD, 1 + int(rtt / span)))
        p["lead"] = min(p["cap"], p["lead"] + 1)
        p["window_start"] = now

    def _admit(self, peer, fid, start, proof, now):
        # Ordinary and repeated requests keep the original token bucket.
        # A fresh receipt from this peer's own earlier window only authorizes
        # consecutive offsets of that offer. Bound receipt history separately.
        flow = self.schedule and isinstance(proof, str) and (not proof or valid_id(proof))
        stream = self.streams.get(peer)
        continuing = (flow and proof and stream and stream["id"] == fid
                      and stream["next"] == start and proof in stream["receipts"]
                      and now < stream["expires"])
        if continuing:
            # A longer path needs a longer receipt history, never more
            # consecutive requests per receipt. Retire older proofs as
            # progress advances. Repetition cannot refill the fast bucket.
            used = stream.get("uses", 0) if stream.get("last") == proof else 0
            if used >= MAX_AHEAD:
                return False
            due = max(now - (MAX_AHEAD - 1) * FLOW_INTERVAL, stream["due"])
            if due > now:
                return False
            stream["due"] = due + FLOW_INTERVAL * .9
            stream["last"], stream["uses"] = proof, used + 1
            del stream["receipts"][:stream["receipts"].index(proof)]
        else:
            due = max(now - 2 * INTERVAL, self.rate.get(peer, now - 2 * INTERVAL))
            if due > now:
                return False
            self.rate[peer] = due + INTERVAL
            if not flow:
                return None
            opening = (not proof and start == SPAN and stream and stream["id"] == fid
                       and stream["next"] == start and now < stream["expires"])
            if not opening:
                stream = self.streams[peer] = dict(id=fid, receipts=[],
                                                 due=now - (MAX_AHEAD - 1) * FLOW_INTERVAL)
        ticket = secrets.token_hex(12)
        stream["receipts"] = stream["receipts"][-(PIPELINE - 1):] + [ticket]
        stream["next"] = start + SPAN
        stream["expires"] = now + 45
        return ticket

    def receive(self, peer, event):
        kind, fid = event.get("t"), event.get("id")
        if not valid_id(fid):
            return
        key = (peer, fid)
        if kind == "offer":
            size, name, digest = event.get("size"), event.get("name"), event.get("sha")
            if (type(size) is not int or not 0 < size <= LIMIT or not safe_name(name)
                    or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)):
                return
            if key not in self.offers and sum(k[0] == peer for k in self.offers) < 12:
                self.offers[key] = dict(name=name, size=size, sha=digest,
                                        flow=type(event.get("flow")) is int and event["flow"] == 1,
                                        lead=type(event.get("lead")) is int and event["lead"] == PIPELINE)
                p = self.pending
                if p and p["paused"] and p["key"] == key:
                    if all(self.offers[key][k] == p["meta"][k] for k in ("name", "size", "sha")):
                        p["meta"].update(self.offers[key])
                        self._resume(p)
                        self.notify("File available again. Resuming download.")
                    else:
                        self.cancel("The file changed. Choose it again to start over.")
                else:
                    self.notify(f"{peer[2:12]} offered {name} in Files.")
        elif kind == "remove":
            self.offers.pop(key, None)
            if self.pending and self.pending["key"] == key:
                self.cancel("The sender stopped sharing.")
        elif kind == "get" and fid in self.local:
            audience, data, offer = self.local[fid]
            start = event.get("offset")
            if (audience not in (ALL, peer) or type(start) is not int
                    or not 0 <= start < offer["size"] or start % SPAN):
                return
            skip = event.get("skip", 0)
            if (type(skip) is not int or not 0 <= skip < WINDOW
                    or (skip and event.get("flow") != "") or start + skip * CHUNK >= offer["size"]):
                return
            # Bound work even if another member requests the same bytes repeatedly.
            ticket = self._admit(peer, fid, start, event.get("flow"), time.monotonic())
            if ticket is False:
                return
            try:
                block = data.window(start) if isinstance(data, FileSource) else data[start:start + SPAN]
            except (OSError, ValueError):
                self.unshare(fid)
                self.notify("Sharing stopped. The selected file changed or is unavailable.")
                return
            for i in range(skip * CHUNK, len(block), CHUNK):
                reply = dict(t="data", id=fid, offset=start + i)
                if not i and ticket:
                    reply["ticket"] = ticket
                reply["body"] = encode_block(block[i:i + CHUNK])
                if self.send(peer, reply) is False:
                    break
        elif kind == "data" and self.pending and key == self.pending["key"]:
            p = self.pending
            offset, body = event.get("offset"), event.get("body")
            if (p["paused"] or type(offset) is not int or offset < p["received"]
                    or offset >= min(p["asked"], p["meta"]["size"]) or offset % CHUNK
                    or not isinstance(body, str) or len(body) > CHUNK * 4 // 3):
                return
            if offset != p["received"]:
                # This is one ordered link. A later requested block proves a gap.
                # Restart the affected window once; never accept out-of-order data
                # or let duplicates keep the stall timer alive.
                now = time.monotonic()
                if (self.schedule and p["meta"]["flow"] and p.get("gap") != p["received"]
                        and now >= p.get("gap_after", 0)):
                    p["gap"] = p["received"]
                    p["gap_after"] = now + 2
                    self._resume(p)
                return
            try:
                block = decode_block(body, min(CHUNK, p["meta"]["size"] - offset))
            except (ValueError, zlib.error):
                return
            now = time.monotonic()
            # Prefetch only when blocks are arriving quickly. Slow links keep
            # a single window. This changes file requests, never link timing.
            if self.schedule:
                if offset % SPAN == 0 and p["meta"]["flow"] and valid_id(event.get("ticket")):
                    p["proof"] = event["ticket"]
                    if p["meta"]["lead"]:
                        self._tune(p, offset, now)
                # A delayed next reply can mean there was too little in
                # flight. Slow delivery *within* a reply means the sender
                # is already busy. Don't queue more behind it.
                if (p["lead"] > MAX_AHEAD and (offset + CHUNK) % SPAN == 0
                        and now - p["window_start"] > .25):
                    p["lead"] = p["cap"] = MAX_AHEAD
                # A partial window carries no new ticket.
                # Wait for the next valid receipt before
                # pipelining, or competing restart requests replace each other.
                depth = 3
                if p["meta"]["flow"]:
                    depth = p["lead"] if p["proof"] else 1
                p["ahead"] = depth if now - p["updated"] < 1.5 else 1
            p["updated"] = now
            p["received"] += len(block)
            p["digest"].update(block)
            out = p["output"]
            try:
                if out:
                    out.write(block)
                else:
                    p["buf"].extend(block)
                if p["received"] < p["meta"]["size"]:
                    self._more()
                    return
                if p["digest"].hexdigest() != p["meta"]["sha"]:
                    self.cancel("Integrity check failed. Nothing was saved.")
                    return
                if out:
                    out.flush()
                    os.fsync(out.fileno())
                    os.link(out.name, p["path"], follow_symlinks=False)
                else:
                    fd = os.open(p["path"], os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(fd, "wb") as file:
                        file.write(p["buf"])
            except OSError:
                self.cancel("Could not save. Check free space and choose a new name on a local filesystem.")
                return
            self.cancel("Saved " + p["path"].name + " after checking SHA-256.")
