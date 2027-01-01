"""Verify the actual live files against the release commit before publishing."""
import argparse
import ast
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile

REPO = Path(__file__).resolve().parents[1]
LAYOUT = "usr/local/lib/meshtor/layout.py"
PANELS = {"etc/xdg/tint2/tint2rc": "standard",
          "usr/local/share/meshtor/ember.panel": "ember",
          "usr/local/share/meshtor/garrett.panel": "garrett"}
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


def launcher_order(layout):
    # Read the hash-checked release's defaults without executing code from an ISO.
    for node in ast.parse(layout.read_bytes()).body:
        if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        if name == "PINNED_APPS":
            return ("home", *ast.literal_eval(node.value).values())
        if name == "PINS":  # Releases through 0.7.1 used a literal tuple.
            return ("home", *ast.literal_eval(node.value)[1:])
    raise ValueError("Missing default taskbar launchers in layout.py")


def check_tree(root, expected):
    for name, digest in expected.items():
        path = root / name
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).digest() != digest:
            raise ValueError(f"Missing or stale runtime file {name}")
    for name in REQUIRED:
        path = root / name
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Missing installed file {name}")
    # The three tint2 profiles are generated at build time, outside the Git tree.
    # A repack can refresh layout.py but leave the old buttons on the live desktop.
    order = launcher_order(root / LAYOUT)
    for panel, variant in PANELS.items():
        lines = (root / panel).read_text(encoding="utf-8").splitlines()
        if lines.count("button_lclick_command = /usr/local/bin/mesh-home --logout") != 1:
            raise ValueError(f"Expected one logout command in {panel}")
        entries = (line.partition("=") for line in lines)
        pins = [value.strip() for key, _, value in entries if key.strip() == "launcher_item_app"]
        if pins != [f"/usr/local/share/meshtor/{variant}-{app}.desktop" for app in order]:
            raise ValueError(f"Stale taskbar launchers in {panel}. Regenerate the profiles with layout.py.")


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
