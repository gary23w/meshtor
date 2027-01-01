"""Generate user-owned theme files only from the installed profiles and a validated print."""
import json
from pathlib import Path
import re
import tempfile

import appearance
from durable import save_preference
import layout
import studio

THEME = "MeshTorPrint"
SHORTCUTS = ("garrett", "web", "mail", "files", "terminal", "editor", "chat", "games", "tools")
HOME = ("web", "chat", "games", "friends", "files", "tools")


def path():
    import stacks
    return stacks.preference("desktop-print.json", stacks.selection()[0])


def valid(d):
    return (type(d) is dict and set(d) == {"code", "wall", "edge", "clock", "title", "pins", "home"}
            and type(d["home"]) is list and len(d["home"]) == len(HOME) and all(k in d["home"] for k in HOME)
            and studio.valid(d["code"]) and d["wall"] in ("keep", "plate", "solid")
            and d["edge"] in ("top", "bottom") and d["clock"] in ("12", "24")
            and d["title"] in ("left", "center", "right") and type(d["pins"]) is list
            and len(d["pins"]) <= 7 and all(k in SHORTCUTS for k in d["pins"])
            and len(d["pins"]) == len(set(d["pins"])))


def read():
    import stacks
    key, pack = stacks.selection()
    try:
        with stacks.preference("desktop-print.json", key).open("rb") as f:
            raw = f.read(513)
        if len(raw) <= 512:
            value = json.loads(raw)
            if valid(value):
                return value
    except FileNotFoundError:
        return pack.get("desktop")
    except (OSError, ValueError, RecursionError):
        pass
    return None


def save(value):
    if value is not None and not valid(value):
        raise ValueError("Invalid desktop choices")
    save_preference(path(), json.dumps(value).encode("ascii"))


def active():
    value = read()
    return value if value and not appearance.access()[1] else None


def palette(name, value, settings=None):
    return studio.Look("desktop", code=value["code"], base=name).palette if value else appearance.resolve(name, settings)


def illustration(value, width):
    return studio.Look("desktop", code=value["code"]).picture(width)


def files(root, home, name, value, *, offline=False, settings=None, scale=100):
    """Do not read commands, icon paths or XML from a print, a peer or a user entry."""
    if value is not None and not valid(value):
        raise ValueError("Invalid desktop choices")
    p = palette(name, value, settings)
    if scale != 100:
        p = p._replace(pixels=round(p.pixels * scale / 100))
    theme = home / ".themes" / THEME
    layout.install_frame(root, p, folder=theme, justify=value["title"] if value else "left")
    source, panel = layout.profile(root, appearance.THEMES[name])
    config = source.read_text().replace(f"<name>{p.system_name}</name>", f"<name>{THEME}</name>")
    config = re.sub(r'(<font place="(?:Active|Inactive)Window">\s*<name>)[^<]+',
                    lambda m: m[1] + p.heading, config)
    bar = layout.panel(panel.read_text(), p)
    if value is None:
        return config.encode(), bar.encode()
    shortcuts = {}
    for key in ("chat", "games", "tools"):
        file = theme / (key + ".desktop")
        file.write_text("[Desktop Entry]\nType=Application\nName=" + key.title() +
                        "\nIcon=" + p.app_icon(key) + "\nExec=/usr/local/bin/" + key + "\n")
        shortcuts[key] = str(file)
    pins = re.findall(r"^launcher_item_app = (.*)$", bar, flags=re.M)
    if len(pins) != len(layout.PINS):
        raise ValueError("Missing installed launchers")
    shortcuts.update(zip(SHORTCUTS[:6], pins[1:]))
    items = [pins[0]] + [shortcuts[key] for key in value["pins"] if not (offline and key == "chat")]
    lines = []
    values = {"panel_position": value["edge"] + " center horizontal",
              "time1_format": "%I:%M %p" if value["clock"] == "12" else "%H:%M",
              "task_font": p.heading + " 9"}
    for line in bar.splitlines():
        key = line.partition("=")[0].strip()
        if key == "launcher_item_app":
            lines.extend("launcher_item_app = " + item for item in items)
            items = []
        elif key in values:
            lines.append(key + " = " + values.pop(key))
        else:
            lines.append(line)
    lines.extend(key + " = " + item for key, item in values.items())
    return config.encode(), ("\n".join(lines) + "\n").encode()


def paint(value, width, height):
    """One static full-screen composition. No animation or persistent decoder."""
    import backgrounds
    look = studio.Look("desktop", code=value["code"])
    color = look.palette.panel
    if not look.scene or not (480 <= width <= 4096 and 320 <= height <= 2400):
        return False
    image = look.picture(min(width, height * 3))
    if image is None:
        return False
    from gi.repository import GdkPixbuf
    canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, width, height)
    canvas.fill((int(color[1:], 16) << 8) | 255)
    x, y = (width-image.get_width())//2, (height-image.get_height())//2
    image.composite(canvas, x, y, image.get_width(), image.get_height(), x, y, 1., 1.,
                    GdkPixbuf.InterpType.NEAREST, 255)
    with tempfile.NamedTemporaryFile(suffix=".png") as png:
        canvas.savev(png.name, "png", ["compression"], ["1"])
        return backgrounds.paint(Path(png.name), "stretch")


def fit_profiles(profiles, p, scale, shield):
    """Adapt only the installed frame and panel fields. Never load commands from settings."""
    import start_panel
    config, bar = (raw.decode() for raw in profiles)
    config = re.sub(r'(<font place="(?:Active|Inactive)Window">\s*<name>[^<]+</name>\s*<size>)\d+',
                    lambda m: m[1] + str(round(13 * scale / 100)), config)
    values = {"panel_size": f"100% {start_panel.bar_height(scale)}",
              "launcher_icon_size": str(round(24 * scale / 100)),
              "task_font": f"{p.face} {round(p.pixels * .64 * scale / 100)}",
              "time1_font": f"DejaVu Sans Mono Bold {round(10 * scale / 100)}",
              "time2_font": f"{p.face} {round(8 * scale / 100)}",
              "button_font": f"DejaVu Sans Bold {round(16 * scale / 100)}"}
    # Bundled launcher glyphs are bright for the dark desktop. Tint2 can
    # darken their existing masks without rewriting any desktop entries.
    if studio.light(p.panel) > .5:
        values["launcher_icon_asb"] = "100 -100 -100"
    if shield:
        values.update(task_text="0", task_tooltip="0", task_thumbnail="0", task_icon="1")
    lines = []
    for line in bar.splitlines():
        key = line.partition("=")[0].strip()
        lines.append(key + " = " + values.pop(key) if key in values else line)
    lines.extend(k + " = " + v for k, v in values.items())
    return config.encode(), ("\n".join(lines) + "\n").encode()
