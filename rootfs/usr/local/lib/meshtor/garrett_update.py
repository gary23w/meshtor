"""Upgrade the desktop user's copy of Garrett through MeshTor. Never run package scripts."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading

BUNDLED = Path("/opt/agent-garrett")
STORE = Path.home() / ".local/share/meshtor/garrett"
SOURCE = Path(__file__).with_name("agent-garrett.sources")
LAUNCHER = Path("usr/bin/agent-garrett")
PROGRAMS = (LAUNCHER, "usr/lib/agent-garrett/garrett", "usr/lib/agent-garrett/bin/neuron")
VERSION = r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}"
PROXY = "socks5h://127.0.0.1:9150/"
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}


class UpgradeError(Exception):
    pass


def number(version):
    if not re.fullmatch(VERSION, version):
        raise UpgradeError("Unrecognized Agent Garrett version.")
    return tuple(map(int, version.split(".")))


def bundled_version():
    text = (BUNDLED / "release.sha256").read_text().strip()
    match = re.fullmatch(r"[a-f0-9]{64}  agent-garrett-(" + VERSION + r")-linux-x86_64\.tar\.gz", text)
    if not match:
        raise UpgradeError("Could not identify the bundled Agent Garrett version.")
    return match[1]


def complete(tree):
    return all((tree / name).is_file() and os.access(tree / name, os.X_OK) for name in PROGRAMS)


def active():
    base = bundled_version()
    try:
        selected = (STORE / "current").read_text().strip()
        if number(selected) > number(base) and complete(STORE / selected):
            return selected
    except FileNotFoundError:
        pass
    return base


def program():
    """Keep the original launcher and profile if there is no newer installed copy."""
    try:
        version = active()
        if version != bundled_version():
            return str(STORE / version / LAUNCHER)
    except (OSError, ValueError, UpgradeError):
        pass
    return str(BUNDLED / "bin/agent-garrett")


def apt(work, tool, *args):
    # Private lists, trust root, cache and status. No host hooks or other repositories.
    config = work / "apt.conf"
    config.write_text('Dir::Etc::parts "-";\nDir::Etc::main "-";\n')
    options = [
        f"Dir::Etc::sourcelist={SOURCE}", "Dir::Etc::sourceparts=-",
        "Dir::Etc::trusted=-", "Dir::Etc::trustedparts=-",
        f"Dir::State={work}", "Dir::State::status=/dev/null",
        f"Dir::Cache={work}", f"Dir::Log={work}",
        "Acquire::Languages=none", "Acquire::Retries=2", "Acquire::AllowInsecureRepositories=false",
        "Acquire::https::AllowRedirect=false", "Acquire::https::Timeout=90",
        f"Acquire::https::Proxy={PROXY}", f"Acquire::http::Proxy={PROXY}",
        "APT::Get::AllowUnauthenticated=false", "APT::Update::Error-Mode=any",
    ]
    flags = [item for option in options for item in ("-o", option)]
    return subprocess.run(["/usr/bin/" + tool, *flags, *args], cwd=work, timeout=300,
                          check=True, capture_output=True, text=True,
                          env=dict(ENV, APT_CONFIG=str(config))).stdout


def candidate(work):
    (work / "lists/partial").mkdir(parents=True)
    apt(work, "apt-get", "update")
    entry = apt(work, "apt-cache", "--no-all-versions", "show", "agent-garrett:amd64")
    fields = dict(line.split(": ", 1) for line in entry.splitlines()
                  if line and not line.startswith(" ") and ": " in line)
    if (fields.get("Package") != "agent-garrett" or fields.get("Architecture") != "amd64"
            or not re.fullmatch(r"[a-f0-9]{64}", fields.get("SHA256", ""))
            or not re.fullmatch(VERSION, fields.get("Version", ""))):
        raise UpgradeError("The signed repository has no compatible Garrett package.")
    return fields["Version"], fields["SHA256"]


def stage(work, version, digest):
    apt(work, "apt-get", "download", "agent-garrett:amd64=" + version)
    package = work / f"agent-garrett_{version}_amd64.deb"
    with package.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise UpgradeError("The Garrett download failed verification.")
    tree = work / "app"
    subprocess.run(["/usr/bin/dpkg-deb", "--extract", package, tree], timeout=60, check=True,
                   capture_output=True, env=ENV)
    if not complete(tree):
        raise UpgradeError("The package is missing a required program.")
    result = subprocess.run([tree / LAUNCHER, "--build-version"], timeout=20, check=True,
                            cwd=work, capture_output=True, text=True, env=dict(ENV, HOME=str(work)))
    if result.stdout.strip() != version:
        raise UpgradeError("The new Garrett build did not pass its launch check.")
    (tree / ".garrett-package").write_text(digest + "\n")
    return tree


def upgrade(report):
    if os.geteuid() == 0:
        raise UpgradeError("Run the upgrade as your desktop user.")
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STORE.is_symlink() or STORE.stat().st_uid != os.getuid():
        raise UpgradeError("Check ownership of your Garrett update folder.")
    STORE.chmod(0o700)
    with (STORE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpgradeError("A Garrett upgrade is already running.") from None
        old = active()
        with tempfile.TemporaryDirectory(prefix=".staging-", dir=STORE) as temp:
            work = Path(temp)
            report("Checking the signed Garrett repository through MeshTor…")
            version, digest = candidate(work)
            if number(version) < number(old):
                raise UpgradeError("The repository is older than your installed version. Try again later.")
            if version == old:
                return f"Agent Garrett {old} is already up to date."
            report(f"Downloading and checking Agent Garrett {version}…")
            tree = stage(work, version, digest)
            # Publish only after verification. Existing processes can finish on their old version.
            final = STORE / version
            if final.is_symlink() or (final.exists() and not (final / ".garrett-package").is_file()):
                raise UpgradeError("An existing folder blocks this upgrade. Your files are unchanged.")
            if final.exists():
                final.rename(work / "interrupted")
            tree.rename(final)
            pointer = work / "current"
            pointer.write_text(version + "\n")
            pointer.replace(STORE / "current")
            for previous in STORE.iterdir():
                if (re.fullmatch(VERSION, previous.name) and previous.name not in (old, version)
                        and not previous.is_symlink() and (previous / ".garrett-package").is_file()):
                    shutil.rmtree(previous, ignore_errors=True)
    return f"Agent Garrett {version} is installed. Your next launch will use it."


def run_window():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    window = Gtk.Window(title="Upgrade Agent Garrett")
    window.set_icon_name("agent-garrett")
    window.set_position(Gtk.WindowPosition.CENTER)
    window.set_border_width(22)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    window.add(box)
    title = Gtk.Label()
    title.set_markup("<b>Upgrading Agent Garrett</b>")
    spinner = Gtk.Spinner()
    spinner.start()
    status = Gtk.Label(label="Connecting through MeshTor…", wrap=True, max_width_chars=50)
    close = Gtk.Button(label="Close")
    close.set_sensitive(False)
    for item in (title, spinner, status, close):
        box.pack_start(item, False, False, 0)
    close.connect("clicked", lambda *_: window.destroy())
    window.connect("delete-event", lambda *_: not close.get_sensitive())
    window.connect("destroy", lambda *_: Gtk.main_quit())

    def finish(success, message):
        spinner.stop()
        spinner.hide()
        title.set_markup("<b>Done</b>" if success else "<b>Upgrade unavailable</b>")
        status.set_text(message)
        close.set_sensitive(True)
        close.grab_focus()

    def worker():
        try:
            message = upgrade(lambda text: GLib.idle_add(status.set_text, text))
        except UpgradeError as error:
            GLib.idle_add(finish, False, str(error))
        except (OSError, subprocess.SubprocessError, ValueError):
            GLib.idle_add(finish, False, "Check Tor, free space and the signed repository, then try again.")
        else:
            GLib.idle_add(finish, True, message)

    window.show_all()
    threading.Thread(target=worker, daemon=True).start()
    Gtk.main()


if __name__ == "__main__":
    if sys.argv[1:] or os.geteuid() == 0:
        raise SystemExit("Open Upgrade Agent Garrett from MeshTor Web as your desktop user.")
    os.umask(0o077)
    run_window()
