"""Local desktop preferences. No peer or browsing state."""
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
    config = path().with_name("access")
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as f:
        f.write(bytes([49 if large else 48, 49 if contrast else 48]))
    os.replace(f.name, config)
