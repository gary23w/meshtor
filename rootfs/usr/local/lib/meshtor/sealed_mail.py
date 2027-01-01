"""Copy an opaque MeshTor handoff through a plain-text mailbox.

The mailbox provider sees headers and timing. Structural checks do not
authenticate anything. Only the offline destination can verify the packet.
"""
import base64
import binascii
import os
import stat

BEGIN = "-----BEGIN MESHTOR PACKET-----"
END = "-----END MESHTOR PACKET-----"
HEADER = b"MTP1\0\0\0\0"
BLOCK = 64 * 1024  # one block fits Mail's 128 KiB message limit after encoding


def valid(packet):
    return len(packet) == BLOCK and packet.startswith(HEADER)


def load(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as src:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size != BLOCK:
            raise ValueError("Mail takes a single 64 KiB packet. Use private Files for larger packets.")
        packet = src.read(BLOCK + 1)
    if not valid(packet):
        raise ValueError("Choose a sealed MeshTor packet. Keep keys and originals offline.")
    return BEGIN + "\n" + base64.encodebytes(packet).decode("ascii") + END


def unpack(text):
    if len(text) > 128 * 1024 or not text.startswith(BEGIN):
        return None
    lines = text.rstrip("\r\n").splitlines()
    if len(lines) < 3 or lines[0] != BEGIN or lines[-1] != END:
        return None
    try:
        packet = base64.b64decode("".join(lines[1:-1]), validate=True)
    except (binascii.Error, ValueError):
        return None
    return packet if valid(packet) else None


def save(path, packet):
    if not valid(packet):
        raise ValueError("Invalid packet.")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(packet)
