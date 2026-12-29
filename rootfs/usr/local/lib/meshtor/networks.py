"""Opt-in room bookmarks on the installed system's unlocked LUKS2 filesystem."""
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat
from contextlib import contextmanager

FILENAME = "networks.json"
LIMIT = 64


def available():
    if not Path("/etc/meshtor-installed").is_file():
        return False
    try:
        device = os.stat("/").st_dev
        path = f"/sys/dev/block/{os.major(device)}:{os.minor(device)}/dm/uuid"
        return (Path(path).read_text().startswith("CRYPT-LUKS2-")
                and Path.home().stat().st_dev == device)
    except OSError:
        return False


def valid_name(value):
    return (isinstance(value, str) and 0 < len(value) <= 40
            and value.isprintable() and value == value.strip())


def valid_code(value):
    return isinstance(value, str) and re.fullmatch("[A-Z2-7]{29}", value)


@contextmanager
def directory(create=False):
    if not available():
        raise OSError("Encrypted storage unavailable")
    path = Path.home() / ".local/share/meshtor"
    if create:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (info.st_uid != os.getuid() or info.st_mode & 0o077
                or info.st_dev != os.stat("/").st_dev):
            raise OSError("Unsafe bookmark directory")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def read(fd, filename=FILENAME, limit=65536):
    try:
        handle = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return {}
    with os.fdopen(handle, "rb") as file:
        info = os.fstat(handle)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > limit
                or info.st_dev != os.fstat(fd).st_dev):
            raise OSError("Unsafe bookmark file")
        try:
            records = json.load(file)
        except RecursionError:
            raise ValueError("Invalid bookmark file") from None
        if filename != FILENAME:
            return records
        if not isinstance(records, dict) or len(records) > LIMIT or not all(
                valid_name(name) and valid_code(code) for name, code in records.items()):
            raise ValueError("Invalid bookmark file")
        return records


def replace(fd, records, filename=FILENAME):
    if not records:
        os.unlink(filename, dir_fd=fd)
    else:
        temp = ".save-" + secrets.token_hex(12)
        handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(records, file, sort_keys=True)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, filename, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            try:
                os.unlink(temp, dir_fd=fd)
            except FileNotFoundError:
                pass
    os.fsync(fd)


def saved():
    try:
        with directory() as fd:
            return read(fd)
    except FileNotFoundError:
        return {}


def save(name, code):
    code = code.replace("-", "")
    if not valid_name(name) or not valid_code(code):
        raise ValueError("Invalid bookmark")
    with directory(create=True) as fd:
        records = read(fd)
        if name in records or code in records.values():
            raise FileExistsError("Already saved")
        if len(records) >= LIMIT:
            raise ValueError("Bookmark limit reached")
        records[name] = code
        replace(fd, records)


def forget(name, code):
    with directory() as fd:
        records = read(fd)
        if records.get(name) != code:
            raise ValueError("Selection has changed")
        del records[name]
        replace(fd, records)
