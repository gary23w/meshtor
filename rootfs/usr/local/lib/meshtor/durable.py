"""Finish local writes before telling the desktop a save succeeded."""
import os
import tempfile


def flush_file(file):
    file.flush()
    os.fsync(file.fileno())


def sync_folder(folder):
    fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_preference(config, data):
    folder = config.parent
    first = not folder.exists()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as file:
        try:
            file.write(data)
            flush_file(file)
        except OSError:
            os.unlink(file.name)
            raise
    try:
        os.replace(file.name, config)
    except OSError:
        os.unlink(file.name)
        raise
    sync_folder(folder)
    if first:
        # Persist the newly created .config/meshtor directory entries as well.
        sync_folder(folder.parent)
        sync_folder(folder.parent.parent)
