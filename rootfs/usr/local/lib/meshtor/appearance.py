"""One local desktop preference. No peer or browsing state."""
import os
from pathlib import Path
import tempfile

THEMES = ("0rcus", "Standard")


def path():
    return Path.home() / ".config" / "meshtor" / "appearance"


def read():
    try:
        with path().open("rb") as f:
            if f.read(16) == b"Standard\n":
                return "Standard"
    except OSError:
        pass
    return "0rcus"


def write(name):
    if name not in THEMES:
        raise ValueError("Unknown theme")
    config = path()
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as f:
        f.write((name+"\n").encode("ascii"))
    os.replace(f.name, config)
