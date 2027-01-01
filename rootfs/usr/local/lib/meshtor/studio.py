"""Local styles. A portable print contains only six design choices and one RGB color."""
import json
from pathlib import Path
import re

import appearance
from durable import save_preference

# Paper, panel, raised panel, rule, text, muted, accent, second ink, caution and error.
# The order is part of the print format. Keep existing numbers stable.
INKS = (
    ("Salt", "#faf4df", "#f1e9d1", "#e6dcc0", "#b3a989", "#162e36", "#485952", "#aa381b", "#24595e", "#794909", "#982625"),
    ("Midnight", "#101928", "#172337", "#20324a", "#41556d", "#f6ebd7", "#b1bfce", "#ffc270", "#90d6cd", "#ffe593", "#ffa18e"),
    ("Moss", "#102a23", "#17382f", "#214739", "#506e58", "#f3eed5", "#bed1bd", "#d5e87f", "#f2b395", "#ffe29c", "#ffa997"),
    ("Garnet", "#311423", "#401d2d", "#532638", "#804359", "#ffe9cf", "#e3b9b6", "#ffac86", "#f5d68b", "#ffd391", "#ffa6af"),
    ("Mist", "#e9f3f3", "#dcebea", "#ccdfdf", "#91aaaa", "#162c3a", "#3b5564", "#135780", "#773c54", "#744609", "#8d2836"),
    ("Carbon", "#101011", "#1a1a1c", "#28282a", "#535357", "#f9f9f6", "#c6c5c1", "#fafafa", "#c6c5c1", "#ffe4aa", "#ffb1aa"),
)
FACES = ("DejaVu Serif", "DejaVu Sans", "DejaVu Sans Mono")
SCENES = ("coast", "train", "glass", "")
TARGETS = ("web", "chat", "mail", "tools")
# Name, task, local pin, and the optional control and value for this challenge.
# A stamp is a local decoration, never part of a portable print or a message.
STAMPS = json.loads(Path(__file__).with_name("stamps.json").read_text(encoding="utf-8"))
PAGE = "style.mesh"
TITLE = "Internet style"
FORMAT = re.compile(r"print1-([0-5])([0-3])([0-2])([0-2])([0-2])([01])-([a-f0-9]{6})")


def light(rgb):
    channels = [int(rgb[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(weight * (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)
               for c, weight in zip(channels, (.2126, .7152, .0722)))


def valid(code):
    match = isinstance(code, str) and FORMAT.fullmatch(code)
    if not match:
        return False
    ink = light("#" + match[7])
    for color in INKS[int(match[1])][1:4]:
        paper = light(color)
        if (max(ink, paper) + .05) / (min(ink, paper) + .05) < 4.5:
            return False
    return True


def catalog():
    return dict(inks=INKS, stamps=STAMPS, scenes=[
        (Path(__file__).parent / "prints" / (name + ".svg")).read_text(encoding="utf-8")
        for name in SCENES if name])


def empty():
    return {"looks": {}, "collect": False, "earned": [], "pin": ""}


def book(pack):
    return pack.get("plugins", {}).get("stamps", STAMPS)


def read(selection=None):
    import stacks
    key, pack = selection or stacks.selection()
    try:
        with stacks.preference("studio.json", key).open("rb") as f:
            raw = f.read(1025)
        if len(raw) <= 1024:
            data = checked(json.loads(raw))
            if set(data["earned"]) <= book(pack).keys():
                return data
    except (OSError, ValueError, RecursionError):
        pass
    return dict(empty(), looks=pack.get("looks", {}).copy())


def checked(data):
    if isinstance(data, dict) and data.keys() == empty().keys():
        looks, earned, pin = data["looks"], data["earned"], data["pin"]
        if (type(data["collect"]) is bool and type(looks) is dict and
                all(k in TARGETS and valid(v) for k, v in looks.items()) and
                type(earned) is list and len(earned) <= len(STAMPS) and
                all(type(k) is str and k in STAMPS for k in earned) and
                len(set(earned)) == len(earned) and
                (pin == "" or (type(pin) is str and pin in earned))):
            return data
    raise ValueError("Invalid style settings")


def save(current, request, selection=None):
    """Replace just one setting. The portal serializes changes under the hub lock."""
    import stacks
    key, pack = selection or stacks.selection()
    rules = book(pack)
    data = dict(current, looks=current["looks"].copy(), earned=current["earned"].copy())
    target = request.get("target")
    if target == "album":
        data.update(collect=request["collect"], pin=request["pin"])
    elif target == "clear-album":
        data.update(collect=False, pin="", earned=[])
    elif target in (*TARGETS, "set"):
        code = request["code"]
        if code != "" and not valid(code):
            raise ValueError("Invalid print")
        for app in TARGETS if target == "set" else (target,):
            if code:
                data["looks"][app] = code
            elif app in pack.get("looks", {}):
                data["looks"][app] = pack["looks"][app]
            else:
                data["looks"].pop(app, None)
        if code and data["collect"]:
            if target in rules:
                index, value = rules[target][3:]
                if (index is None or int(code[7 + index]) == value) and target not in data["earned"]:
                    data["earned"].append(target)
            source = request.get("source")
            if "remix" in rules and valid(source) and source != code and "remix" not in data["earned"]:
                data["earned"].append("remix")
    else:
        raise ValueError("Unknown target")
    checked(data)
    if data != current:
        save_preference(stacks.preference("studio.json", key), json.dumps(data).encode("ascii"))
    return data


class Look:
    """Resolve only bundled colors, fonts and drawings for a native app."""
    def __init__(self, app, *, code=None, base=None):
        import stacks
        selected = stacks.selection() if code is None else None
        data = read(selected) if selected else empty()
        self.palette = appearance.resolve(base or appearance.read())
        self.face = FACES[1]
        self.spacing = self.size = 1
        self.scene = self.pin = ""
        self.rows = False
        self.code = data["looks"].get(app) if code is None else code
        large, contrast = appearance.access()
        if not valid(self.code) or contrast:
            self.code = None
            return
        match = FORMAT.fullmatch(self.code)
        base, scene, face, self.spacing, self.size, layout = map(int, match.groups()[:6])
        self.rows = bool(layout)
        self.scene, self.face = SCENES[scene], FACES[face]
        if large:
            self.size = 2
        if data["collect"] and data["pin"]:
            self.pin = book(selected[1])[data["pin"]][2]
        _, bg, panel, raised, edge, text, muted, _, secondary, caution, danger = INKS[base]
        self.palette = self.palette._replace(
            bg=bg, panel=panel, raised=raised, edge=edge, accent="#" + match[7],
            text=text, muted=muted, secondary=secondary, caution=caution,
            danger=danger, thread=raised, heading=self.face)

    def picture(self, width):
        if not self.scene:
            return None
        try:
            import gi
            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf, GLib
        except (ImportError, ValueError):
            return None
        try:
            template = (Path(__file__).parent / "prints" / (self.scene + ".svg")).read_text("ascii")
            svg = template.replace("#fffffe", self.palette.panel).replace(
                "#111111", self.palette.text).replace("#bf462b", self.palette.accent)
            loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
            loader.set_size(width, round(width / 3))
            loader.write(svg.encode("ascii"))
            loader.close()
            return loader.get_pixbuf()
        except (OSError, GLib.Error):
            return None
