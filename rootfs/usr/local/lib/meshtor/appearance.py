"""Local desktop preferences. No peer or browsing state."""
import json
from functools import lru_cache
from pathlib import Path
import re
from typing import NamedTuple

from durable import save_preference


class Theme(NamedTuple):
    label: str
    variant: str
    bg: str
    panel: str
    raised: str
    edge: str
    accent: str
    text: str
    muted: str
    secondary: str
    caution: str
    danger: str
    thread: str
    heading: str = "DejaVu Sans"
    face: str = "DejaVu Sans"
    pixels: int = 14

    @property
    def system_name(self):
        return {"standard": "MeshTor", "ember": "MeshTorEmber", "garrett": "MeshTorGarrett"}[self.variant]

    def app_icon(self, name):
        return f"/usr/share/pixmaps/{name}-{self.variant}.png"

    @property
    def icon(self):
        return f"/usr/share/pixmaps/meshtor-{self.variant}.png"


# Preference keys are stable, including installations that saved Standard.
DEFAULT = "Standard"
THEMES = {
    DEFAULT: Theme("Loom", "standard", "#100e17", "#191623", "#2d2340",
                   "#423651", "#65edb8", "#f4f0fb", "#bdb5cd",
                   "#cf9bff", "#ffd086", "#ff9288", "#493063", "Arimo", "Arimo", 15),
    "Agent Garrett": Theme("Agent Garrett", "garrett", "#000000", "#0c0c0c", "#202020",
                           "#494949", "#ffffff", "#ffffff", "#bdbdbd",
                           "#cdcdcd", "#ffffff", "#ffffff", "#202020"),
    "0rcus": Theme("0rcus", "ember", "#100d10", "#1b1518", "#2c1c1d",
                   "#4a3333", "#ff914c", "#fff1e3", "#c9b7b1",
                   "#ffcf8f", "#ffbb6b", "#ff9984", "#42231a", "Chakra Petch"),
}
CHOICES = {key: theme.label for key, theme in THEMES.items()}


def desk_palette(p):
    """The sixteen RGB slots in Garrett's desk/src/theme.zig, without executable config."""
    colors = (p.bg, p.panel, p.raised, p.edge, p.text, p.muted, p.muted, p.edge,
              p.accent, p.secondary, p.accent, p.secondary, p.caution, p.danger, p.caution, p.accent)
    return " ".join([p.variant, *(color[1:] for color in colors)]).encode("ascii")


def publish_desk(runtime, theme):
    save_preference(runtime / "meshtor-desk.palette", desk_palette(theme))


_SAVED = {(key + "\n").encode("ascii"): key for key in THEMES}
_LIMIT = max(map(len, _SAVED)) + 1


def gtk_css(p):
    """Shared GTK chrome. Leave site content and native control sizing alone."""
    # Match Adwaita's orientation selectors so its inset stripes don't win
    # in apps that use the installed theme without an application provider.
    def tabs(*states):
        return ", ".join(f"notebook > header.{side} > tabs > tab:{state}"
                         for side in ("top", "bottom", "left", "right") for state in states)

    return f"""
        window, viewport, dialog {{background:{p.bg};color:{p.text};font-family:'{p.face}';font-size:{p.pixels}px;}}
        entry, button, menu, popover, tooltip, check, radio {{
            background:{p.panel}; color:{p.text}; border:1px solid {p.edge};
            border-radius:6px; box-shadow:none; text-shadow:none; transition:none;
        }}
        button:hover:not(:backdrop):not(:disabled), menuitem:hover {{background:{p.raised}; color:{p.accent};}}
        entry:focus, button:hover:not(:backdrop):not(:disabled) {{border-color:{p.accent};}}
        entry selection, check:checked, radio:checked {{
            background:{p.accent}; color:{p.bg}; border-color:{p.accent};
        }}
        button:focus, checkbutton:focus {{outline:2px solid {p.accent};outline-offset:-3px;}}
        button:disabled, menuitem:disabled {{color:{p.muted};}}
        notebook > header {{background:{p.panel};}}
        {tabs("hover")} {{background:{p.edge};color:{p.text};box-shadow:none;}}
        {tabs("checked", "checked:hover")} {{background:{p.raised};color:{p.text};box-shadow:none;}}
        scrollbar trough {{background:{p.bg};}}
        scrollbar slider {{background:{p.edge};border:0;border-radius:5px;}}
        scrollbar slider:hover {{background:{p.muted};}}
    """


def path():
    return Path.home() / ".config" / "meshtor" / "appearance"


def read():
    try:
        with path().open("rb") as f:
            return _SAVED.get(f.read(_LIMIT), DEFAULT)
    except OSError:
        return DEFAULT


def write(name):
    if not isinstance(name, str) or name not in THEMES:
        raise ValueError("Unknown theme")
    save_preference(path(), (name + "\n").encode("ascii"))


def access():
    try:
        with path().with_name("access").open("rb") as f:
            data = f.read(4)
            if data in (b"00", b"01", b"10", b"11"):
                return data[:1] == b"1", data[1:] == b"1"
    except OSError:
        pass
    return False, False


def save_access(large, contrast):
    data = bytes([49 if large else 48, 49 if contrast else 48])
    save_preference(path().with_name("access"), data)


# These choices stay on this machine. A design stack or page can never
# supply paths, CSS, font names, commands or desktop access preferences.
FONTS = ("Arimo", "Noto Sans", "DejaVu Sans", "Tinos", "DejaVu Serif", "Cousine")
SCALES = (0, 100, 125, 150, 175, 200, 250, 300)


class Personal(NamedTuple):
    paper: str = "Loom"
    face: str = FONTS[0]
    pixels: int = 15
    accent: str = ""
    text: str = ""
    scale: int = 0
    compact: bool = False


@lru_cache(maxsize=1)
def papers():
    from studio import INKS
    result = {"Loom": THEMES[DEFAULT],
              "Slate": Theme("Slate", "standard", "#101c24", "#172832", "#203945",
                             "#34505b", "#83e1cb", "#faf4e6", "#b3c8cc", "#ffbb80",
                             "#ffce82", "#ff968c", "#294753")}
    for name, bg, panel, raised, edge, text, muted, accent, second, caution, danger in INKS:
        result[name] = Theme(name, "standard", bg, panel, raised, edge, accent, text,
                             muted, second, caution, danger, raised)
    return result


def contrast(color, surface):
    from studio import light
    a, b = light(color), light(surface)
    return (max(a, b) + .05) / (min(a, b) + .05)


def loom(settings):
    if (not isinstance(settings.paper, str) or settings.paper not in papers()
            or settings.face not in FONTS or type(settings.pixels) != int
            or not 12 <= settings.pixels <= 20 or type(settings.scale) != int
            or settings.scale not in SCALES or type(settings.compact) != bool):
        raise ValueError("Choose a listed palette, font and size.")
    p = papers()[settings.paper]
    for title, color in (("Accent", settings.accent), ("Text", settings.text)):
        if color == "":
            continue
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(title + " needs a six-digit hex color, like #83e1cb.")
        if min(contrast(color, bg) for bg in (p.bg, p.panel, p.raised)) < 4.5:
            raise ValueError(title + " needs more contrast. Try a " +
                             ("lighter" if contrast("#ffffff", p.bg) > 4.5 else "darker") + " color.")
    return p._replace(face=settings.face, heading=settings.face, pixels=settings.pixels,
                      accent=settings.accent or p.accent, text=settings.text or p.text)


def browser_look(name):
    """A validated, local-only theme for the bundled start page."""
    if name != DEFAULT:
        return None
    p = resolve(name)
    return dict(face=p.face, pixels=p.pixels, colors=[p.bg, p.panel, p.raised, p.edge, p.text,
                p.muted, p.accent, p.secondary, p.caution, p.danger])


def personal():
    try:
        with path().with_name("loom.json").open("rb") as f:
            raw = f.read(513)
        if len(raw) <= 512:
            data = json.loads(raw)
            if isinstance(data, dict) and data.keys() == set(Personal._fields):
                settings = Personal(**data)
                loom(settings)
                return settings
    except (OSError, ValueError, RecursionError, TypeError):
        pass
    return Personal()


def save_personal(settings):
    loom(settings)
    save_preference(path().with_name("loom.json"), json.dumps(settings._asdict()).encode("ascii"))


def resolve(name, settings=None):
    return loom(settings or personal()) if name == DEFAULT else THEMES[name]


def shield():
    # Fail closed on an unreadable or damaged preference. A missing file
    # retains the behavior of the existing desktop and host clipboard tool.
    try:
        with path().with_name("screen-privacy").open("rb") as f:
            return f.read(2) != b"0"
    except FileNotFoundError:
        return False
    except OSError:
        return True


def save_shield(enabled):
    save_preference(path().with_name("screen-privacy"), b"1" if enabled else b"0")
