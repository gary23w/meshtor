"""Verify the actual live files against the release commit before publishing."""
import argparse
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile

REPO = Path(__file__).resolve().parents[1]
PANELS = ("etc/xdg/tint2/tint2rc", "usr/local/share/meshtor/ember.panel",
          "usr/local/share/meshtor/garrett.panel")
REQUIRED = ("usr/local/lib/meshtor/storm.so", "usr/local/lib/meshtor/live",
            "usr/local/lib/meshtor/meshtor", "usr/local/bin/sunless",
            "usr/share/luanti/games/minetest_game/game.conf", "usr/games/luanti",
            "var/lib/dpkg/info/base-files.list", "var/lib/dpkg/info/adduser.list")


def sources(commit):
    # Compare with the immutable Git tree, even if the builder has separate worktrees.
    archive = subprocess.check_output(
        ["git", "archive", "--format=tar", commit, "--", "rootfs"], cwd=REPO)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as items:
        for entry in items:
            if entry.isdir():
                continue
            path = Path(entry.name).relative_to("rootfs")
            if not entry.isfile() or ".." in path.parts:
                raise ValueError(f"Unexpected entry {entry.name}")
            files[str(path)] = hashlib.sha256(items.extractfile(entry).read()).digest()
    if "etc/meshtor-version" not in files:
        raise ValueError("Missing release version")
    return files


def check_tree(root, expected):
    for name, digest in expected.items():
        path = root / name
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).digest() != digest:
            raise ValueError(f"Missing or stale runtime file {name}")
    for name in REQUIRED:
        path = root / name
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Missing installed file {name}")
    for panel in PANELS:
        text = (root / panel).read_text()
        if text.splitlines().count("button_lclick_command = /usr/local/bin/mesh-home --logout") != 1:
            raise ValueError(f"Expected one logout command in {panel}")


def verify(iso, commit):
    expected = sources(commit)
    with tempfile.TemporaryDirectory(prefix="meshtor-runtime-") as temp:
        squash = Path(temp) / "filesystem.squashfs"
        root = Path(temp) / "root"
        with squash.open("wb") as output:
            subprocess.run(["isoinfo", "-R", "-i", iso, "-x", "/live/filesystem.squashfs"],
                           stdout=output, check=True)
        subprocess.run(["unsquashfs", "-no-progress", "-strict-errors", "-processors", "2",
                        "-no-wildcards", "-d", root, squash, *expected, *REQUIRED, *PANELS], check=True)
        check_tree(root, expected)
        version = (root / "etc/meshtor-version").read_text().strip()
        if iso.name != f"meshtor-os-{version}-amd64.iso":
            raise ValueError("Wrong release version inside ISO")
    print(f"Verified {len(expected)} tracked runtime files, installed components and all three taskbars.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path)
    parser.add_argument("--commit", default="HEAD")
    args = parser.parse_args()
    verify(args.iso, args.commit)
