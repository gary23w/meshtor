"""A publisher-approved collection for one Tor Internet, held in memory.

The signed index authenticates the ordered blocks of a bounded container.
Only inert previews cross the portal API. Never interpret guest paths or
hand an executable to an installer based solely on the publisher signature.
"""
import base64
from html.parser import HTMLParser
import json
import math
import re
import struct
import time
import zlib

import pages
from editions import Edition, digest, safe_text, source, LIFETIME
from pages import require, text, wire

PREFIX = '["library1",'
BLOCK = 24 * 1024
MAX = 2 * 1024 * 1024
MAX_FILES = 24
MAX_TEXT = 256 * 1024
ACTIONS = ("publish", "withdraw", "sync", "share", "discard", "view", "package", "catalog")
TYPES = {"html", "css", "png", "md", "txt", "deb"}
FORMAT = b"MTLIB1\n"


def kind(name):
    require(type(name) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+_~%-]{0,110}\.[a-zA-Z]+", name),
            "Use simple filenames without directories or spaces.")
    suffix = name.rsplit(".", 1)[1].lower()
    require(suffix in TYPES, "Choose HTML, CSS, PNG, Markdown, text or a Debian package.")
    if suffix == "deb":
        require(re.fullmatch(r"[a-z0-9][a-z0-9+.-]{1,80}(?:_[A-Za-z0-9.+~%-]+_(?:amd64|all))?\.deb", name),
                "Keep the original Debian package name.")
    return suffix


def package_name(name):
    require(kind(name) == "deb")
    return name[:-4].split("_")[0]


def check(name, data):
    suffix = kind(name)
    require(data and len(data) <= MAX, "Empty or oversized file.")
    if suffix == "deb":
        require(data.startswith(b"!<arch>\ndebian-binary ") and len(data) >= 72, "Choose a Debian package.")
    elif suffix == "png":
        require(data[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" and len(data) >= 33,
                "Invalid PNG image.")
        w, h = struct.unpack(">II", data[16:24])
        require(0 < w <= 2048 and 0 < h <= 2048, "PNG dimensions must be at most 2048 by 2048.")
        pos = 8
        for _ in range(4096):
            require(pos + 12 <= len(data), "Truncated PNG.")
            length, chunk = struct.unpack_from(">I4s", data, pos)
            require(chunk not in (b"acTL", b"fcTL", b"fdAT"), "Choose a static PNG.")
            pos += length + 12
            require(pos <= len(data), "Invalid PNG chunk.")
            if chunk == b"IEND":
                require(pos == len(data) and not length, "Invalid PNG ending.")
                break
        else:
            raise ValueError("Too many PNG chunks.")
    else:
        require(len(data) <= (65536 if suffix == "html" else MAX_TEXT), "Shorten this document.")
        safe_text(data.decode("utf8").replace("\r\n", "\n"))
    return suffix


def pack(files):
    require(type(files) is list and 1 <= len(files) <= MAX_FILES, "Choose 1 to 24 files.")
    items, parts, seen = [], [], set()
    total = 0
    for item in files:
        name, enc = item["name"], item["data"]
        require(type(enc) is str and len(enc) <= 4 * math.ceil(MAX/3))
        raw = base64.b64decode(enc, validate=True)
        suffix = check(name, raw)
        require(name.lower() not in seen, "Use unique filenames.")
        seen.add(name.lower())
        total += len(raw)
        require(total <= MAX, "A collection can contain up to 2 MiB.")
        part = raw if suffix in ("deb", "png") else zlib.compress(raw, 4)
        items.append([name, len(raw), len(part)])
        parts.append(part)
    raw = FORMAT + wire(items).encode() + b"\n" + b"".join(parts)
    require(len(raw) <= MAX + 8192, "Reduce the collection size.")
    return raw, total


def unpack(raw, count, total):
    require(raw.startswith(FORMAT) and 1 <= count <= MAX_FILES and 0 < total <= MAX)
    header, sep, body = raw[len(FORMAT):].partition(b"\n")
    require(sep and len(header) <= 4096)
    index = json.loads(header)
    require(type(index) is list and len(index) == count)
    files, seen = {}, set()
    pos = size = pixels = 0
    for name, length, taken in index:
        suffix = kind(name)
        require(name.lower() not in seen and type(length) is int and type(taken) is int)
        require(0 < length <= total - size and 0 < taken <= len(body) - pos)
        part = body[pos:pos+taken]
        if suffix not in ("deb", "png"):
            stream = zlib.decompressobj()
            part = stream.decompress(part, length + 1)
            require(stream.eof and not stream.unused_data and not stream.unconsumed_tail)
        require(len(part) == length)
        check(name, part)
        if suffix == "png":
            w, h = struct.unpack(">II", part[16:24])
            pixels += w*h
            require(pixels <= 8 * 1024 * 1024, "Reduce total image dimensions.")
        files[name] = part
        seen.add(name.lower())
        size += length
        pos += taken
    require(pos == len(body) and size == total)
    return files


class Preview(HTMLParser):
    """Return text runs and local references. No HTML or stylesheet is injected."""
    def __init__(self, files):
        super().__init__()
        self.files, self.nodes = files, []
        self.images = set()
        self.hidden, self.mode, self.target = None, "p", ""

    def append(self, tag, value, target=""):
        require(len(self.nodes) < 1500, "Too many page elements.")
        self.nodes.append([tag, value, target])

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        if tag in ("script", "style", "iframe", "template", "object", "noscript", "head", "form", "svg"):
            self.hidden = tag
            return
        if tag in ("h1", "h2", "h3", "li", "code", "pre", "strong", "p"):
            self.mode = tag
        if tag in ("img", "a"):
            attrs = dict(attrs)
            ref = attrs.get("src" if tag == "img" else "href")
            if ref in self.files:
                if tag == "img" and kind(ref) == "png" and ref not in self.images:
                    # Do not duplicate large data URIs for repeated image references.
                    self.images.add(ref)
                    self.append("img", (attrs.get("alt") or "")[:120], ref)
                if tag == "a" and kind(ref) != "deb":
                    self.target = ref

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden == tag:
                self.hidden = None
            return
        if tag == "a":
            self.target = ""
        if tag == self.mode:
            self.mode = "p"

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.append(self.mode, safe_text(data.strip()), self.target)


def describe(files):
    items = []
    for name, raw in files.items():
        suffix = kind(name)
        item = dict(name=name, kind=suffix, size=len(raw), sha256=digest(raw))
        if suffix == "html":
            parser = Preview(files)
            parser.feed(raw.decode().replace("\r\n", "\n"))
            parser.close()
            item["nodes"] = parser.nodes
        elif suffix == "png":
            item["image"] = base64.b64encode(raw).decode()
        elif suffix == "deb":
            item["package"] = package_name(name)
        else:
            item["text"] = raw.decode()
        items.append(item)
    return items


class Library(Edition):
    protocol, domain = "library1", "library-v1"
    block_size, window, quota = BLOCK, 8, 96
    max_frame = 36000

    @staticmethod
    def validate(meta, network):
        require(type(meta) is dict and set(meta) == {"network", "title", "source", "expires",
                                                     "size", "hashes", "count", "total"})
        require(meta["network"] == network)
        text(meta["title"], 80)
        source(meta["source"])
        require(type(meta["expires"]) is int and time.time() < meta["expires"] <= time.time() + LIFETIME + 30)
        require(type(meta["count"]) is int and 1 <= meta["count"] <= MAX_FILES)
        require(type(meta["total"]) is int and 0 < meta["total"] <= MAX)
        size, hashes = meta["size"], meta["hashes"]
        require(type(size) is int and 1 <= size <= MAX + 8192 and type(hashes) is list
                and len(hashes) == math.ceil(size / BLOCK))
        require(all(type(h) is str and re.fullmatch("[a-f0-9]{64}", h) for h in hashes))

    def reset(self, meta=None):
        self.publisher = None
        super().reset(meta)

    def known(self, peer):
        # Acknowledge the index only to its authenticated sender, regardless
        # of whether we ever requested, viewed or shared any of the files.
        return [self.key] if self.key and peer == self.publisher else []

    def announce(self, record, room, peer, nonce, known=None):
        self.expire()
        if self.key and self.key == known:
            body = [nonce, self.revision, self.key]
            proof = pages.signed(record, "library-current-v1", body)
            self.post(room, peer, "index", json.loads(proof))
        else:
            super().announce(record, room, peer, nonce)

    def index(self, record, peer, message, now):
        body, sig = message
        nonce, revision, meta = body
        if type(meta) is str:
            require(peer == self.publisher and meta == self.key and revision == self.revision
                    and peer in self.challenges and nonce == self.challenges[peer])
            identity = pages.details(record["token"])
            require(identity["id"] == self.meta["network"])
            pages.verify(identity["pub"], "library-current-v1", body, sig)
            del self.challenges[peer]
            self.offers[peer] = now + 32
            return
        super().index(record, peer, message, now)
        self.publisher = peer if self.meta else None

    def discard(self):
        super().discard()
        self.files = {}

    def status(self):
        state = super().status()
        if state:
            state.update(count=self.meta["count"], unpacked=self.meta["total"])
        return state

    def advance(self):
        while self.cursor in self.blocks:
            self.cursor += 1
        if self.complete:
            try:
                raw = b"".join(self.blocks[i] for i in range(self.cursor))
                self.files = unpack(raw, self.meta["count"], self.meta["total"])
                describe(self.files)
            except (ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError,
                    AssertionError, zlib.error):
                self.discard()
                self.bad_text = True

    def change(self, network, owner, data):
        self.expire()
        action = data["action"]
        require(action in ACTIONS)
        if action == "publish":
            require(owner and data.get("public") is True, "Only the owner can publish public files.")
            raw, total = pack(data["files"])
            files = unpack(raw, len(data["files"]), total)
            try:
                describe(files)
            except AssertionError:
                raise ValueError("Malformed HTML.") from None
            parts = [raw[i:i+BLOCK] for i in range(0, len(raw), BLOCK)]
            meta = dict(network=network, title=text(data["title"], 80), source=source(data.get("source", "")),
                        expires=int(time.time()) + LIFETIME, size=len(raw), hashes=list(map(digest, parts)),
                        count=len(files), total=total)
            self.revision = max(self.revision + 1, int(time.time()*1000))
            self.reset(meta)
            self.until = time.monotonic() + LIFETIME
            self.blocks = dict(enumerate(parts))
            self.files, self.cursor, self.sharing = files, len(parts), True
            return {}
        if action in ("view", "package", "catalog"):
            require(self.complete and data.get("id") == self.key, "Collection changed or incomplete.")
            if action == "catalog":
                return dict(packages=[n for n in self.files if kind(n) == "deb"])
            if action == "view":
                return dict(id=self.key, files=describe(self.files))
            name = data["name"]
            require(kind(name) == "deb" and name in self.files)
            raw = self.files[name]
            return dict(id=self.key, name=package_name(name), sha256=digest(raw),
                        data=base64.b64encode(raw).decode())
        return super().change(network, owner, data)
