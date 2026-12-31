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
    heading: str = "DejaVu Sans"

    @property
    def icon(self):
        suffix = "" if self.variant == "ember" else "-" + self.variant
        return f"/usr/share/pixmaps/meshtor{suffix}.png"


# Keep the original preference IDs so installed desktops retain their choice.
DEFAULT = "Standard"
THEMES = {
    DEFAULT: Theme("Peaceful", "standard", "#09141e", "#10212f", "#162f3e",
                   "#254250", "#72edc2", "#f1faff", "#aec9dc"),
    "Agent Garrett": Theme("Agent Garrett", "garrett", "#000000", "#0d0d0d", "#202020",
                           "#494949", "#ffffff", "#ffffff", "#bdbdbd"),
    "0rcus": Theme("0rcus", "ember", "#100d10", "#1b1518", "#2c1c1d",
                   "#3c2929", "#ff8039", "#fff1e3", "#c9b7b1", "Chakra Petch"),
}
CHOICES = {key: theme.label for key, theme in THEMES.items()}
_SAVED = {(key + "\n").encode("ascii"): key for key in THEMES}
_LIMIT = max(map(len, _SAVED)) + 1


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
