"""One local Start panel per desktop login. No command execution over the socket."""
import os
from pathlib import Path
import socket

from layout import PANEL_HEIGHT


def endpoint():
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    info = runtime.stat()
    if not runtime.is_absolute() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("A private desktop runtime directory is required")
    return str(runtime / "meshtor-start.sock")


def toggle():
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(0.3)
        client.sendto(b"toggle", endpoint())


def listen(glib, switch):
    address = endpoint()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server.setblocking(False)
    # Only the desktop supervisor starts this process. Its predecessor may
    # have exited before removing the socket.
    Path(address).unlink(missing_ok=True)
    server.bind(address)
    os.chmod(address, 0o600)

    def receive(*_):
        try:
            if server.recv(16) == b"toggle":
                switch()
        except BlockingIOError:
            pass
        return True

    glib.io_add_watch(server.fileno(), glib.PRIORITY_DEFAULT, glib.IO_IN, receive)
    return server


def geometry(width, height):
    # Leave a gap above tint2's 38 pixel bar, even before it reserves space.
    gap = 8
    w = min(836, max(1, width - gap * 2))
    h = min(574, max(1, height - PANEL_HEIGHT - gap * 2))
    return gap, max(0, height - PANEL_HEIGHT - gap - h), w, h
