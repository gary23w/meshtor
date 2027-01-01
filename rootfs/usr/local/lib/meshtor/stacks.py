"""Small portable design stacks. All rendering and actions belong to local apps."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import appearance
import cabinet
import desktop_print
from durable import save_preference
import studio

BUNDLED = Path(__file__).with_name("designs.json")
MAX_BYTES = 8192
CAPACITY = 12
PAGE = "design.mesh"
LABEL = "Design stack"
PREFIX = "design1-"
ID = re.compile("[0-9a-f]{64}")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def identifier(value):
    return hashlib.sha256(encode(value)).hexdigest()


def stamps(book):
    if type(book) is not dict or not book.keys() <= studio.STAMPS.keys():
        return False
    for target, entry in book.items():
        if type(entry) is not list or len(entry) != 5:
            return False
        title, task, mark, field, value = entry
        if not (cabinet.text(title, 28) and cabinet.text(task, 120) and
                cabinet.text(mark, 4) and len(mark) == 1):
            return False
        if field is None and value is None:
            continue
        if not (target != "remix" and type(field) is type(value) is int and
                0 <= field < 6 and 0 <= value < (6, 4, 3, 3, 3, 2)[field]):
            return False
    return True


# Each plug-in accepts a fixed data type. Never import a module named in a pack.
PLUGINS = {"challenge": cabinet.challenge, "gallery": cabinet.gallery, "stamps": stamps}


def validate(pack):
    if (type(pack) is not dict or type(pack.get("version")) is not int or pack["version"] != 1 or
            not cabinet.text(pack.get("name"), 40) or len(encode(pack)) > MAX_BYTES or
            pack.keys() - {"version", "name", "looks", "desktop", "front", "plugins"}):
        raise ValueError("Expected a named version 1 design up to 8 KiB.")
    looks, plugins = pack.get("looks", {}), pack.get("plugins", {})
    if type(looks) is not dict or not all(k in studio.TARGETS and studio.valid(v) for k, v in looks.items()):
        raise ValueError("Invalid app or print code.")
    if "desktop" in pack and not desktop_print.valid(pack["desktop"]):
        raise ValueError("Invalid desktop layout.")
    if "front" in pack and not cabinet.front(pack["front"]):
        raise ValueError("Invalid front page or pixel art.")
    if type(plugins) is not dict or not all(k in PLUGINS and PLUGINS[k](v) for k, v in plugins.items()):
        raise ValueError("Unknown plug-in or invalid plug-in data.")
    if not (looks or plugins or "desktop" in pack or "front" in pack):
        raise ValueError("Choose at least one part of the design.")
    return pack


def descriptor(key):
    return {"label": LABEL, "body": PREFIX + key}


def offered(doc):
    page = (doc or {}).get("pages", {}).get(PAGE, {})
    body = page.get("body", "")
    if page.get("label") == LABEL and body.startswith(PREFIX) and ID.fullmatch(body[len(PREFIX):]):
        return body[len(PREFIX):]
    return ""


def path(name):
    return appearance.path().with_name(name)


def stamp(file):
    try:
        st = file.stat()
        return st.st_ino, st.st_size, st.st_mtime_ns
    except OSError:
        return None


@lru_cache(maxsize=2)
def _load(file, fingerprint):
    if fingerprint is None:
        return {}
    try:
        with file.open("rb") as stream:
            raw = stream.read((MAX_BYTES + 1) * CAPACITY + 3)
        values = json.loads(raw)
        if type(values) is list and len(values) <= CAPACITY:
            return {identifier(p): validate(p) for p in values}
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return {}


def catalog_file(file):
    return _load(file, stamp(file))


def catalog():
    local = path("downloads.json")
    return catalog_file(BUNDLED), catalog_file(local)


def selection():
    bundled, saved = catalog()
    try:
        with path("selected-design").open("rb") as stream:
            key = stream.read(65).decode("ascii")
    except FileNotFoundError:
        key = next(iter(bundled), "")
    except (OSError, UnicodeError):
        key = ""
    pack = bundled.get(key) or saved.get(key)
    return (key, pack) if pack else ("", {})


def active():
    return selection()[1]


def preference(name, key):
    return path(name if not key else key + "-" + name)


def select(key):
    if type(key) is not str or (key and not any(key in group for group in catalog())):
        raise ValueError("Design is unavailable.")
    save_preference(path("selected-design"), key.encode("ascii"))


def menu():
    bundled, saved = catalog()
    return {"active": selection()[0], "items": [
        {"id": k, "name": v["name"], "installed": k in bundled,
         "parts": [*v.get("looks", {}), *(x for x in ("desktop", "front") if x in v),
                   *(p for p, data in v.get("plugins", {}).items() if data)]}
        for k, v in (bundled | saved).items()]}


def save_download(key, pack):
    if key != identifier(validate(pack)):
        raise ValueError("Different design.")
    bundled, saved = catalog()
    if key in bundled or key in saved:
        return
    if len(saved) >= CAPACITY:
        raise ValueError("Design shelf is full.")
    save_preference(path("downloads.json"), encode([*saved.values(), pack]))


def forget(key):
    _, saved = catalog()
    if key == selection()[0] or key not in saved:
        raise ValueError("Switch designs first.")
    save_preference(path("downloads.json"), encode([p for k, p in saved.items() if k != key]))
