"""Owner-signed, data-only Internet pages. No remote code, links or markup."""
import base64
import hashlib
import ipaddress
import json
import re
import secrets

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

import networks
import studio
import cabinet

PROFILE = "internets.json"
COLORS = ("mint", "sky", "amber", "lilac")
HOME = "home.mesh"
MAX_PAGES = 16
GLOBAL = {"title": "Global", "intro": "Start your own Internet, join friends or browse onion sites.",
          "color": "amber", "pages": {}, "version": 1}
LOCAL = dict(GLOBAL, title="Offline LAN", intro="Create an Internet or join a host on this local network. Peers can see local IP addresses.")
PRIVATE = dict(GLOBAL, title="Private", intro="Global is off. Create a private Internet or use an invitation.")


class Problem(ValueError):
    pass


def require(condition, message="Invalid Internet data."):
    if not condition:
        raise Problem(message)


def text(value, limit, empty=False):
    require(isinstance(value, str) and (empty or value.strip()) and value.isprintable()
            and len(value.encode()) <= limit, f"Use printable text up to {limit} bytes.")
    return value


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", value))
    raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    require(encode(raw) == value)
    return raw


def wire(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True, ensure_ascii=True, allow_nan=False)


def valid_page(name):
    require(isinstance(name, str) and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?\.mesh", name),
            "Use a name like garden.mesh with letters, digits and internal hyphens.")


def document(doc):
    require(type(doc) is dict and set(doc) == {"title", "intro", "color", "pages", "version"})
    text(doc["title"], 48)
    text(doc["intro"], 320, True)
    require(doc["color"] in COLORS and type(doc["version"]) is int and 0 < doc["version"] < 2**53)
    pages = doc["pages"]
    require(type(pages) is dict and len(pages) <= MAX_PAGES and HOME not in pages,
            "Use up to 16 pages. home.mesh is reserved.")
    for name, page in pages.items():
        valid_page(name)
        require(type(page) is dict and set(page) == {"label", "body"})
        text(page["label"], 60)
        text(page["body"], 640, True)
    require(len(wire(doc)) <= 40000, "This page collection is too large.")
    return doc


def local_ip(value, lab=False):
    addr = ipaddress.IPv4Address(text(value, 15))
    require((lab and str(addr) == "127.0.0.1") or any(addr in ipaddress.ip_network(net)
            for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")),
            "Enter the host's private or link-local IPv4 address.")
    return str(addr)


def signing(record):
    return Ed25519PrivateKey.from_private_bytes(decode(record["owner"]))


def key_for(pub, password):
    require(isinstance(password, str) and 14 <= len(password) <= 256 and password.strip() == password,
            "Use a unique passphrase of 14 to 256 characters with no leading or trailing spaces.")
    return Scrypt(salt=b"MeshTor Internet v1\0" + pub, length=32, n=65536, r=8, p=1).derive(password.encode())


def details(token):
    require(isinstance(token, str) and len(token) <= 115 and token[:5] in ("mt1.t", "mt1.l"))
    payload = decode(token[5:])
    require(len(payload) in (48, 76))
    pub = payload[:32]
    return {"id": hashlib.sha256(pub).hexdigest()[:32], "offline": token[4] == "l",
            "locked": len(payload) == 76, "pub": pub, "box": payload[32:]}


def create(title, color, listed, offline, password):
    private = Ed25519PrivateKey.generate()
    pub = private.public_key().public_bytes_raw()
    prefix = "mt1.l" if offline else "mt1.t"
    secret = secrets.token_bytes(16)
    box = secret
    if password:
        nonce = secrets.token_bytes(12)
        box = nonce + AESGCM(key_for(pub, password)).encrypt(nonce, secret, prefix.encode() + pub)
    token = prefix + encode(pub + box)
    doc = document(dict(GLOBAL, pages={}, title=title, intro="Welcome to " + text(title, 48) + ".", color=color))
    return {"token": token, "owner": encode(private.private_bytes_raw()), "secret": secret.hex(),
            "listed": bool(listed and not offline), "mesh": bool(listed and not offline),
            "doc": doc, "name": title, "host": ""}


def join(token, password, address, offline, lab=False):
    data = details(token)
    require(offline == data["offline"], "Reboot in the matching mode for this invitation.")
    host = local_ip(address, lab) if offline else ""
    secret = data["box"]
    if data["locked"]:
        key = key_for(data["pub"], password)
        try:
            secret = AESGCM(key).decrypt(secret[:12], secret[12:], token[:5].encode() + data["pub"])
        except InvalidTag:
            raise Problem("Incorrect passphrase or damaged invitation.") from None
    else:
        require(not password, "This invitation does not require a passphrase.")
    return {"token": token, "secret": secret.hex(), "name": "New Internet", "host": host,
            "listed": False}


def signed(record, kind, body):
    message = wire([kind, body]).encode()
    return wire([body, encode(signing(record).sign(message))])


def verify(pub, kind, body, sig):
    try:
        Ed25519PublicKey.from_public_bytes(pub).verify(decode(sig), wire([kind, body]).encode())
    except InvalidSignature:
        raise Problem("Unverified signature.") from None


def listing_kind(wider, mesh):
    require(not (wider and mesh))
    if mesh:
        return "listing-mesh-v2"
    return "listing-neighbors-v1" if wider else "listing-v1"


def listing(record, now, *, wider=False, mesh=False):
    require(record["listed"] and not details(record["token"])["offline"])
    require(not mesh or record.get("mesh") is True)
    kind = listing_kind(wider, mesh)
    return signed(record, kind, [record["token"], record["doc"]["title"], int(now) + 75])


def read_listing(payload, now, *, wider=False, mesh=False):
    require(len(payload) <= 480)
    body, sig = json.loads(payload)
    token, name, expiry = body
    data = details(token)
    require(type(expiry) is int and now < expiry <= now + 90 and not data["offline"])
    text(name, 48)
    verify(data["pub"], listing_kind(wider, mesh), body, sig)
    return data["id"], {"token": token, "name": name, "locked": data["locked"], "expires": expiry}


def check_profile(key, record, offline):
    require(type(record) is dict and type(record.get("web", False)) is bool)
    text(record.get("alias", ""), 48, True)
    valid_page(record.get("start", HOME))
    if key == "global":
        require(set(record).issubset({"alias", "start", "color", "web", "intro"}))
        text(record.get("intro", ""), 320, True)
        require(record.get("color", "mint") in COLORS)
        return
    data = details(record["token"])
    require(data["id"] == key and data["offline"] == offline)
    require("look" not in record or studio.valid(record["look"]))
    require("front" not in record or cabinet.front(record["front"]))
    require(re.fullmatch("[0-9a-f]{32}", record["secret"]) and type(record["listed"]) is bool)
    text(record["name"], 48)
    if "owner" in record:
        require(type(record.get("mesh", False)) is bool)
        require(signing(record).public_key().public_bytes_raw() == data["pub"])
        document(record["doc"])
    else:
        require(not record["listed"] and "doc" not in record)
        if offline:
            local_ip(record["host"])


def store(key, record, offline):
    with networks.directory(create=True) as fd:
        items = networks.read(fd, PROFILE, 2_000_000)
        require(isinstance(items, dict))
        if record is None:
            items.pop(key, None)
        else:
            check_profile(key, record, offline)
            items[key] = record
        require(len(items) <= 32 and len(wire(items)) <= 1800000, "Saved Internet limit reached.")
        networks.replace(fd, items, PROFILE)


def load(offline):
    try:
        with networks.directory() as fd:
            items = networks.read(fd, PROFILE, 2_000_000)
    except FileNotFoundError:
        return {}
    require(isinstance(items, dict) and len(items) <= 32)
    for key, record in items.items():
        # A damaged cosmetic preference must not lock the owner out of their keys.
        if isinstance(record, dict) and "look" in record and not studio.valid(record["look"]):
            del record["look"]
        if isinstance(record, dict) and "front" in record and not cabinet.front(record["front"]):
            del record["front"]
        check_profile(key, record, offline)
    return items
