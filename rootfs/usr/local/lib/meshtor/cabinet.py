"""Personal print drawer and the data-only cards an Internet owner can offer."""
import json
import re

import appearance
import studio
from discussions import CREDENTIAL, HANDLE
from durable import save_preference

CARDS = {"front": ("layout.mesh", "Front page layout"),
         "challenge": ("challenge.mesh", "Print challenge"),
         "gallery": ("gallery.mesh", "Club print gallery"),
         "profile": ("profile.mesh", "Host profile")}
SECTIONS = ("club", "pages", "library", "reading", "bundle", "directory", "publicPages")
TEMPLATES = ("classic", "gazette", "poster", "plain")
PIXEL = re.compile("[0-3]{64}")
BANNER = re.compile("[0-3]{288}")
PAGE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?\.mesh")


def text(s, limit, blank=False):
    return (type(s) is str and (blank or bool(s.strip())) and s == s.strip()
            and s.isprintable() and len(s.encode()) <= limit and not CREDENTIAL.search(s))


def pixels(s):
    return type(s) is str and bool(PIXEL.fullmatch(s))


def person(value):
    return (type(value) is dict and set(value) == {"name", "bio", "avatar", "status", "code"}
            and type(value["name"]) is str and bool(HANDLE.fullmatch(value["name"]))
            and text(value["bio"], 104, True) and text(value["status"], 36, True)
            and pixels(value["avatar"]) and studio.valid(value["code"]))


def front(value):
    if type(value) is not dict or set(value) != {"template", "order", "hide", "links", "banner", "emblem",
                                                "navigation", "feature"}:
        return False
    order, hide, links = value["order"], value["hide"], value["links"]
    return (value["template"] in TEMPLATES and type(order) is list and len(order) == len(SECTIONS)
            and all(key in order for key in SECTIONS) and type(hide) is list
            and all(key in ("library", "directory", "publicPages", "club") for key in hide)
            and len(hide) == len(set(hide)) and value["navigation"] in ("links", "tabs", "index")
            and type(value["feature"]) is str and (not value["feature"] or bool(PAGE.fullmatch(value["feature"])))
            and type(links) is list and len(links) <= 5
            and all(type(p) is str and PAGE.fullmatch(p) for p in links) and len(links) == len(set(links))
            and type(value["banner"]) is str and (not value["banner"] or bool(BANNER.fullmatch(value["banner"])))
            and (value["emblem"] == "" or pixels(value["emblem"])))


def challenge(value):
    if type(value) is not dict or set(value) != {"title", "prompt", "art", "rule", "choice"}:
        return False
    rule = value["rule"]
    return (text(value["title"], 28) and text(value["prompt"], 140) and pixels(value["art"])
            and value["art"] != "0" * 64 and type(rule) is int and 0 <= rule < 3
            and type(value["choice"]) is int and 0 <= value["choice"] < (6, 4, 3)[rule])


def gallery(value):
    return (type(value) is list and 1 <= len(value) <= 6 and
            all(type(item) is list and len(item) == 3 and text(item[0], 28)
                and text(item[1], 22) and studio.valid(item[2]) for item in value))


def valid(kind, value):
    return {"front": front, "profile": person, "gallery": gallery, "challenge": challenge}[kind](value)


def encode(kind, value):
    if kind == "front":
        value = value.copy()
        for key in ("banner", "emblem"):
            grid = value[key]
            value[key] = "".join(format(int(grid[i:i+2], 4), "x") for i in range(0, len(grid), 2))
        for key in ("order", "hide"):
            value[key] = [SECTIONS.index(k) for k in value[key]]
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def cards(doc):
    """Only recognize complete, valid cards. Keep every other page an ordinary page."""
    result = {}
    for kind, (name, label) in CARDS.items():
        entry = (doc or {}).get("pages", {}).get(name)
        if entry and entry["label"] == label:
            try:
                value = json.loads(entry["body"])
                if kind == "front":
                    for key in ("banner", "emblem"):
                        if type(value[key]) is not str:
                            raise ValueError("Invalid grid")
                        value[key] = "".join(str(int(c, 16)//4)+str(int(c, 16)%4) for c in value[key])
                    for key in ("order", "hide"):
                        indices = value[key]
                        if type(indices) is not list or any(type(i) is not int or not 0 <= i < len(SECTIONS)
                                                            for i in indices):
                            raise ValueError("Invalid section")
                        value[key] = [SECTIONS[i] for i in indices]
                if valid(kind, value):
                    result[kind] = value
            except (ValueError, RecursionError, TypeError, KeyError):
                pass
    return result


def empty():
    return dict(prints={}, people={}, badges={}, pin="", home=None)


def checked(data):
    if type(data) is not dict or data.keys() != empty().keys():
        return False
    for slot, limit, validate in (("prints", 24, studio.valid), ("people", 8, person), ("badges", 32, pixels)):
        items = data[slot]
        if type(items) is not dict or len(items) > limit:
            return False
        for key, value in items.items():
            if not text(key, 28) or not validate(value) or (slot == "people" and key != value["name"]):
                return False
    return (type(data["pin"]) is str and (data["pin"] == "" or data["pin"] in data["badges"])
            and (data["home"] is None or front(data["home"])))


def path():
    return appearance.path().with_name("drawer.json")


def read():
    try:
        with path().open("rb") as file:
            raw = file.read(24577)
        if len(raw) <= 24576:
            data = json.loads(raw)
            if checked(data):
                return data
    except (OSError, ValueError, RecursionError, TypeError):
        pass
    return empty()


def change(current, request, doc, challenge=None):
    data = {k: v.copy() if type(v) is dict else v for k, v in current.items()}
    slot, name, item = request["slot"], request.get("name"), request.get("item")
    if slot == "home":
        data["home"] = item
    elif slot == "pin":
        data["pin"] = name
    elif slot in ("prints", "people", "badges"):
        if request.get("remove") is True:
            del data[slot][name]
            if slot == "badges" and name == data["pin"]:
                data["pin"] = ""
        else:
            if slot == "badges":
                task = cards(doc).get("challenge") or challenge
                if (not task or name != task["title"] or task != request.get("task") or not studio.valid(item)
                        or int(item[7 + task["rule"]]) != task["choice"]):
                    raise ValueError("Challenge changed or incomplete")
                item = task["art"]
            if name in data[slot] and request.get("replace") is not True:
                raise ValueError("Choose a different name")
            data[slot][name] = item
    else:
        raise ValueError("Unknown drawer")
    if not checked(data):
        raise ValueError("Invalid drawer")
    save_preference(path(), json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    return data
