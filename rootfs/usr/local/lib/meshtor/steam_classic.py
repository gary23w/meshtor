"""Play original DOOM data already installed by Steam, without a Windows runtime."""
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workbench import Indicator

GAMES = {
    "1": ("DOOM", "DOOM.WAD", ("1", "1")),
    "2": ("DOOM II", "doom2/DOOM2.WAD", ("1",)),
}
PACKAGES = ("crispy-doom", "libfluidsynth3", "libinstpatch-1.0-2", "libjack-jackd2-0",
            "libopusfile0", "libsdl2-mixer-2.0-0", "libsdl2-net-2.0-0", "libxmp4",
            "timgm6mb-soundfont")
ENGINE = Path("/usr/games/crispy-doom")
PROXY = "socks5h://127.0.0.1:9150/"


def game_file(home, number):
    """Only look for the two original files. Never enumerate a Steam library."""
    library = home / ".steam/root/steamapps/common"
    path = library / "Ultimate Doom/base" / GAMES[number][1]
    try:
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(library.resolve()):
            return None
        with path.open("rb") as stream:
            magic, count, offset = struct.unpack("<4sII", stream.read(12))
            size = os.fstat(stream.fileno()).st_size
        if magic == b"IWAD" and 0 < count <= 65536 and 12 <= offset <= size - count * 16:
            return path
    except (OSError, RuntimeError, struct.error):
        pass
    return None


def firewall():
    if subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", "nftables.service"],
                      timeout=5).returncode:
        raise RuntimeError("Steam game launch needs the MeshTor firewall service.")


def install(directory):
    """Unpack signed-catalog packages as the player, without executing maintainer scripts."""
    if not (Indicator().gate() or {}).get("web"):
        raise RuntimeError("Connect to Tor with web access for the first engine download.")
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".doom-") as tmp:
        tmp = Path(tmp)
        stage = tmp / "engine"
        subprocess.run(["/usr/bin/apt-get", "-o", "APT::Get::AllowUnauthenticated=false",
                        "-o", "Acquire::https::Proxy=" + PROXY, "-o", "Acquire::http::Proxy=" + PROXY,
                        "download", *PACKAGES], cwd=tmp, env=env, check=True, timeout=600)
        for name in PACKAGES:
            matches = list(tmp.glob(name + "_*.deb"))
            if len(matches) != 1 or matches[0].is_symlink() or not matches[0].is_file():
                raise RuntimeError("A Debian game package was missing or ambiguous.")
            subprocess.run(["/usr/bin/dpkg-deb", "-x", str(matches[0]), str(stage)],
                           env=env, check=True, timeout=60)
        if not os.access(stage / "usr/games/crispy-doom", os.X_OK):
            raise RuntimeError("The engine is incomplete.")
        stage.chmod(0o700)
        if directory.exists() or directory.is_symlink():
            raise RuntimeError("The engine directory changed. Reopen Games and try again.")
        stage.rename(directory)


def play(home, number):
    wad = game_file(home, number)
    if not wad:
        raise RuntimeError("Finish installing DOOM + DOOM II in Steam’s default library first.")
    firewall()
    binary = ENGINE
    env = dict(os.environ, SDL_VIDEODRIVER="x11", SDL_RENDER_DRIVER="software")
    if not os.access(binary, os.X_OK):
        directory = home / ".steam/meshtor-crispy"
        if not directory.exists() and not directory.is_symlink():
            print("Play original levels with Crispy Doom. Saves are separate from the remaster.")
            print("Nine Debian packages will be stored on your Steam volume. No administrator access needed.")
            if input("Download the engine over MeshTor? [y/N] ").strip().lower() != "y":
                return 0
            install(directory)
            firewall()
        info = directory.lstat()
        binary = directory / "usr/games/crispy-doom"
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022
                or not os.access(binary, os.X_OK) or not binary.resolve().is_relative_to(directory.resolve())):
            raise RuntimeError("Check the local engine directory under ~/.steam/meshtor-crispy.")
        env["LD_LIBRARY_PATH"] = str(directory / "usr/lib/x86_64-linux-gnu")
        env["SDL_SOUNDFONTS"] = str(directory / "usr/share/sounds/sf2/TimGM6mb.sf2")
    return subprocess.run([str(binary), "-noautoload", "-iwad", str(wad), "-geometry", "800x600",
                           "-warp", *GAMES[number][2]], cwd=home, env=env).returncode


if __name__ == "__main__":
    if os.geteuid() == 0 or len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] not in GAMES):
        sys.exit("Run mesh-doom 1 or mesh-doom 2 as the desktop user.")
    try:
        sys.exit(play(Path.home(), sys.argv[1] if len(sys.argv) == 2 else "1"))
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        if sys.stdin.isatty():
            input("Press Enter to close. ")
        sys.exit(1)
