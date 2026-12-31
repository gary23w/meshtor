"""Local desktop preferences. No peer or browsing state."""
from pathlib import Path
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
                   "#cf9bff", "#ffd086", "#ff9288", "#493063"),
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
    return f"""
        window, viewport, dialog {{background:{p.bg};color:{p.text};}}
        entry, button, menu, popover, tooltip, check, radio {{
            background:{p.panel}; color:{p.text}; border:1px solid {p.edge};
            border-radius:2px; box-shadow:none; text-shadow:none; transition:none;
        }}
        button:hover:not(:backdrop):not(:disabled), menuitem:hover {{background:{p.raised}; color:{p.accent};}}
        entry:focus, button:hover:not(:backdrop):not(:disabled) {{border-color:{p.accent};}}
        entry selection, check:checked, radio:checked {{
            background:{p.accent}; color:{p.bg}; border-color:{p.accent};
        }}
        button:focus, checkbutton:focus {{outline:2px solid {p.accent};outline-offset:-3px;}}
        button:disabled, menuitem:disabled {{color:{p.muted};}}
        scrollbar trough {{background:{p.bg};}}
        scrollbar slider {{background:{p.edge};border:0;border-radius:1px;}}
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
