"""Opt-in Global assets. A fresh origin response must authorize their exact bytes."""
import base64
import hashlib
import re
import time

from destinations import site_key
import asset_formats

LIMIT = 1024 * 1024
COUNT = 8


def origin(value):
    if not isinstance(value, str) or len(value) > 270:
        raise ValueError("Enter a public HTTPS or onion origin.")
    scheme, host = site_key(value)
    root = scheme + "://" + host
    if value not in (root, root + "/"):
        raise ValueError("Use the exact site origin without a path, port or query.")
    return root


def metadata(record, total):
    fields = {"origin", "sizes"}
    if type(record) is not dict or set(record) not in (fields, fields | {"revision"}):
        raise ValueError("Invalid image index.")
    if "revision" in record and not (type(record["revision"]) is int and 0 < record["revision"] < 2**53):
        raise ValueError("Invalid asset revision.")
    if origin(record["origin"]) != record["origin"]:
        raise ValueError("Use the canonical origin.")
    sizes = record["sizes"]
    if (type(sizes) is not list or not 1 <= len(sizes) <= COUNT or
            not all(type(n) is int and 0 < n <= LIMIT for n in sizes)
            or sum(sizes) != total or total > LIMIT):
        raise ValueError("Choose up to eight public assets totaling at most 1 MiB.")


def split(record, binary):
    metadata(record, len(binary))
    offset = 0
    for size in record["sizes"]:
        item = binary[offset:offset+size]
        asset_formats.kind(item)
        yield item
        offset += size


def decode(files):
    if type(files) is not list or not 1 <= len(files) <= COUNT:
        raise ValueError("Choose one to eight files.")
    blobs = []
    remaining = LIMIT
    for value in files:
        if type(value) is not str or len(value) > 4 * ((remaining + 2) // 3):
            raise ValueError("Files must total at most 1 MiB.")
        blob = base64.b64decode(value, validate=True)
        remaining -= len(blob)
        if not blob or remaining < 0:
            raise ValueError("Invalid asset size.")
        blobs.append(blob)
    return blobs


def digest(data):
    return hashlib.sha256(data).hexdigest()


def token(root, blobs):
    blobs = list(blobs)
    legacy = all(blob.startswith(b"\x89PNG") for blob in blobs)
    lines = ["meshtor-images-v1" if legacy else "meshtor-assets-v2", root, *map(digest, blobs)]
    return ("v1=" if legacy else "v2=") + digest(("\n".join(lines) + "\n").encode())


def header_name(expected):
    return "MeshTor-Images" if expected.startswith("v1=") else "MeshTor-Assets"


def prepare(data):
    # Recheck the portal message before using it in the isolated site view.
    if type(data) is not dict or type(data.get("expires")) is not int:
        raise ValueError("Choose an unexpired copy.")
    expiry = data["expires"]
    if not time.time() < expiry <= time.time() + 3630:
        raise ValueError("Choose an unexpired copy.")
    root = origin(data.get("origin"))
    blobs = decode(data.get("files"))
    for blob in blobs:
        asset_formats.kind(blob)
    return root, expiry, token(root, blobs), blobs


def public_lifetime(value):
    # Servers can reorder directives and add horizontal whitespace.
    # Keep the same two required directives, each exactly once. No
    # unrecognized, private, repeated or empty directive is acceptable.
    if not isinstance(value, str) or len(value) > 80 or not value.isascii():
        return False
    parts = [p.strip(" \t").lower() for p in value.split(",")]
    if len(parts) != 2 or parts.count("public") != 1:
        return False
    parts.remove("public")
    return bool(re.fullmatch(r"max-age=[1-9][0-9]{0,8}", parts[0]))


def allowed(pack, uri, status, mime, header):
    # Single-use, public main document only. Fail closed for ambiguous cache
    # instructions, redirects, personalized variants and stale manifests.
    root, expiry, expected, _ = pack
    return (time.time() < expiry and uri == root + "/" and status == 200 and
            mime == "text/html" and header(header_name(expected)) == expected and
            not any(header(name) is not None for name in
                    ("Set-Cookie", "Vary", "WWW-Authenticate", "Content-Range")) and
            public_lifetime(header("Cache-Control")))


def stylesheet(pack):
    # Only validated pixels and reconstructed declarations, never raw CSS.
    properties, rules = [], []
    for blob in pack[3]:
        kind = "png" if pack[2].startswith("v1=") else asset_formats.kind(blob)
        if kind == "css":
            rules.append(asset_formats.style(blob))
            continue
        uri = base64.b64encode(blob).decode("ascii")
        properties.append(f'--meshtor-{kind}-{digest(blob)}:url("data:image/{kind};base64,{uri}")')
    return ":root{" + ";".join(properties) + "}" + "".join(rules)
