"""Read-only, explicitly selected file snapshots for a private MeshTor group."""
import base64
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import time
import unicodedata

LIMIT = 16 * 1024 * 1024
CHUNK = 24 * 1024
WINDOW = 4
ALL = "*"


def safe_name(name):
    return (isinstance(name, str) and 1 <= len(name.encode("utf-8")) <= 180
            and name == name.strip() and not name.startswith((".", "-"))
            and all(c not in "/\\:" and unicodedata.category(c)[0] != "C" for c in name))


def valid_id(fid):
    return isinstance(fid, str) and bool(re.fullmatch("[0-9a-f]{24}", fid))


class Shelf:
    """Requests name only an opaque ID. Paths never come from the network."""

    def __init__(self, send, notify):
        self.send = send
        self.notify = notify
        self.local = {}
        self.offers = {}
        self.pending = None
        self.rate = {}

    def publish(self, path, audience):
        path = Path(path)
        if not safe_name(path.name):
            raise ValueError("Use a short, visible file name without special characters.")
        if len(self.local) >= 12:
            raise ValueError("Unshare a file first. The maximum is 12.")
        remaining = LIMIT - sum(len(v[1]) for v in self.local.values())
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= remaining:
                raise ValueError("Share ordinary, nonempty files up to 16 MiB in total.")
            data = f.read(remaining + 1)
            if len(data) != st.st_size:
                raise ValueError("The file changed while being read.")
        fid = secrets.token_hex(12)
        offer = dict(t="offer", id=fid, name=path.name, size=len(data),
                     sha=hashlib.sha256(data).hexdigest())
        self.local[fid] = (audience, data, offer)
        self.send(audience, offer)
        return fid

    def unshare(self, fid):
        audience, _, _ = self.local.pop(fid)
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
        if self.pending and self.pending["key"] not in self.offers:
            self.cancel("The file is no longer available.")

    def request(self, key, destination):
        if self.pending:
            raise ValueError("A download is in progress.")
        if Path(destination).exists():
            raise ValueError("Choose a new file name. Existing files are never replaced.")
        self.pending = dict(key=key, path=Path(destination), buf=bytearray(),
                            meta=self.offers[key].copy(), updated=time.monotonic())
        self._more()

    def _more(self):
        peer, fid = self.pending["key"]
        self.send(peer, dict(t="get", id=fid, offset=len(self.pending["buf"])))

    def cancel(self, reason):
        self.pending = None
        self.notify(reason)

    def expire(self):
        if self.pending and time.monotonic() - self.pending["updated"] > 90:
            self.cancel("Transfer timed out. No partial file was saved.")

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
                self.offers[key] = dict(name=name, size=size, sha=digest)
                self.notify(f"{peer[2:12]} offered {name} in Files.")
        elif kind == "remove":
            self.offers.pop(key, None)
            if self.pending and self.pending["key"] == key:
                self.cancel("The sender stopped sharing.")
        elif kind == "get" and fid in self.local:
            audience, data, _ = self.local[fid]
            start = event.get("offset")
            if (audience not in (ALL, peer) or type(start) is not int
                    or not 0 <= start < len(data) or start % (CHUNK * WINDOW)):
                return
            # Bound work even if another member requests the same bytes repeatedly.
            now = time.monotonic()
            if now - self.rate.get(peer, -1) < .10:
                return
            self.rate[peer] = now
            for i in range(start, min(start + WINDOW * CHUNK, len(data)), CHUNK):
                self.send(peer, dict(t="data", id=fid, offset=i,
                          body=base64.b64encode(data[i:i + CHUNK]).decode("ascii")))
        elif kind == "data" and self.pending and key == self.pending["key"]:
            p = self.pending
            offset, body = event.get("offset"), event.get("body")
            if (type(offset) is not int or offset != len(p["buf"]) or not isinstance(body, str)
                    or len(body) > CHUNK * 4 // 3):
                return
            try:
                block = base64.b64decode(body, validate=True)
            except ValueError:
                return
            if len(block) != min(CHUNK, p["meta"]["size"] - offset):
                return
            p["updated"] = time.monotonic()
            p["buf"].extend(block)
            if len(p["buf"]) == p["meta"]["size"]:
                self.pending = None
                if hashlib.sha256(p["buf"]).hexdigest() != p["meta"]["sha"]:
                    self.notify("Integrity check failed. Nothing was saved.")
                    return
                try:
                    fd = os.open(p["path"], os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(fd, "wb") as out:
                        out.write(p["buf"])
                except OSError:
                    self.notify("Could not save. Check the destination and available memory.")
                    return
                self.notify("Saved " + p["path"].name + " after checking SHA-256.")
            elif len(p["buf"]) % (CHUNK * WINDOW) == 0:
                self._more()
