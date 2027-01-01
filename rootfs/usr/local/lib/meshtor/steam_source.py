"""Debian's Steam archive fetch, using a fresh, origin-only MeshTor route."""
from contextlib import closing
from pathlib import Path
import hashlib
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from destinations import site_route
from workbench import Indicator

HOST = "repo.steampowered.com"
URL = re.compile(r"https://repo\.steampowered\.com/steam/archive/(stable|beta)/steam_([0-9]+(?:\.[0-9]+){2,5})\.tar\.gz")
# Additional check for the version shipped by trixie. Debian checks its own
# embedded hash for every version, including user-supplied offline archives.
KNOWN = {"1.0.0.83": "791682b0cc7efd946c7002f917c9dd474d2619b7f9ed00891216a8a6b4ac8f82"}


def fetch(url, target):
    match = URL.fullmatch(url)
    if not match:
        raise ValueError("Unexpected Steam archive URL")
    channel, version = match.groups()
    archive = f"steam_{version}.tar.gz"
    gate = Indicator().gate()
    if not gate or not gate["web"]:
        raise ConnectionError("Steam needs a MeshTor connection with web access.")
    # Stable and beta may both contain an identical, versioned Valve source
    # archive. Never follow a redirect or substitute another version.
    channels = [channel]
    if channel == "beta" and version in KNOWN:
        channels.append("stable")
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".steam-fetch-") as tmp:
        pending = Path(tmp) / archive
        _download(gate["generation"], channels, version, pending)
        pending.replace(target)


def _download(generation, channels, version, target):
    archive = target.name
    for source in channels:
        print(f"Downloading {archive} from Valve ({source}) through MeshTor…", flush=True)
        owner, proxy = site_route(generation, HOST, False)
        with closing(owner):
            result = subprocess.run(
                ["/usr/bin/curl", "-q", "--proto", "=https", "--noproxy", "",
                 "--proxy", proxy.replace("socks5://", "socks5h://", 1),
                 "--fail", "--silent", "--show-error", "--connect-timeout", "45",
                 "--max-time", "360", "--max-filesize", "67108864",
                 "--output", str(target), "--write-out", "%{http_code}",
                 f"https://{HOST}/steam/archive/{source}/{archive}"],
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                stdout=subprocess.PIPE, check=False, timeout=365)
        if result.returncode or result.stdout != b"200":
            continue
        if version in KNOWN:
            with target.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != KNOWN[version]:
                    raise ValueError("Steam archive checksum mismatch. Installation stopped.")
        return
    raise ConnectionError(f"Valve's archive was unavailable over Tor. Place the official {archive} "
                          "in ~/Downloads and try again. Debian will verify it before use.")


if __name__ == "__main__":
    if os.geteuid() == 0 or len(sys.argv) != 3:
        sys.exit(2)
    try:
        fetch(sys.argv[1], Path(sys.argv[2]))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
