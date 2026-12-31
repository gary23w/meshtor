"""Build-time selection and final ISO check for the stable Agent Garrett Linux release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

REPO = "gary23w/agent-garrett"
SOURCE = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor/agent-garrett.sources"
COMPONENT = r"(?:0|[1-9][0-9]{0,7})"
TAG = rf"v{COMPONENT}\.{COMPONENT}\.{COMPONENT}"
DESKTOP = Path("share/applications/agent-garrett.desktop")


def fetch(url, limit):
    return subprocess.check_output([
        "curl", "-qfsSL", "--proto", "=https", "--max-time", "180", "--retry", "2",
        "--max-filesize", str(limit), "-H", "Cache-Control: no-cache", url,
    ])


def latest():
    data = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/latest", 2_000_000))
    tag = data["tag_name"]
    if data["draft"] is not False or data["prerelease"] is not False or not re.fullmatch(TAG, tag):
        raise ValueError("GitHub did not identify a stable Garrett release")
    return tag


def signed_checksum(work, url, tag, filename):
    # Use the key already trusted by the OS updater. Never fetch trust material with a release.
    key = SOURCE.read_text().split("Signed-By:\n", 1)[1]
    armor = "\n".join("" if s.strip() == "." else s.strip() for s in key.splitlines()) + "\n"
    keyring = work / "garrett.gpg"
    subprocess.run(["gpg", "--no-options", "--homedir", work, "--batch", "--dearmor",
                    "-o", keyring], input=armor.encode(), check=True)
    manifest = work / f"SHA256SUMS-packages-{tag}.txt"
    signature = work / (manifest.name + ".asc")
    manifest.write_bytes(fetch(url + manifest.name, 1_000_000))
    signature.write_bytes(fetch(url + signature.name, 64_000))
    subprocess.run(["gpgv", "--homedir", work, "--keyring", keyring, signature, manifest], check=True)
    matches = [line.split()[0] for line in manifest.read_text().splitlines()
               if re.fullmatch(r"[a-f0-9]{64}  " + re.escape(filename), line)]
    if len(matches) != 1:
        raise ValueError(f"Expected one signed checksum for {filename}")
    return matches[0]


def prepare(work):
    tag = latest()
    url = f"https://github.com/{REPO}/releases/download/{tag}/"
    filename = f"agent-garrett-{tag[1:]}-linux-x86_64.tar.gz"
    digest = signed_checksum(work, url, tag, filename)
    archive = work / filename
    # Snapshot a local cache before hashing. It cannot override the current version or digest.
    cached = os.environ.get("GARRETT_ARCHIVE")
    if cached:
        shutil.copyfile(cached, archive)
    else:
        archive.write_bytes(fetch(url + filename, 256_000_000))
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Stale or invalid Garrett archive, expected {filename} ({digest})")
    members = set()
    with tarfile.open(archive, "r:gz") as package:
        for member in package:
            if (not (member.isdir() or member.isfile())
                    or Path(member.name).parts[:1] != ("agent-garrett",)
                    or ".." in Path(member.name).parts or Path(member.name) in members):
                raise ValueError("Unexpected path or link in Garrett archive")
            members.add(Path(member.name))
            package.extract(member, work, filter="data")
    bundle = work / "agent-garrett"
    for name in ("bin/agent-garrett", "lib/agent-garrett/garrett", "lib/agent-garrett/bin/neuron"):
        if not (bundle / name).is_file() or not os.access(bundle / name, os.X_OK):
            raise ValueError(f"Missing executable {name}")
    if not (bundle / DESKTOP).is_file() or not (bundle / "lib/agent-garrett/LICENSE").is_file():
        raise ValueError("Missing Garrett desktop entry or license")
    (bundle / "release.sha256").write_text(f"{digest}  {filename}\n")
    files = {p.relative_to("agent-garrett") for p in members if (work / p).is_file()}
    return tag, bundle, files | {Path("release.sha256")}


def check_iso(work, iso, expected, files):
    # Read only /live/filesystem.squashfs from the ISO, even for a repack of an earlier build.
    squash = work / "filesystem.squashfs"
    with squash.open("wb") as output:
        subprocess.run(["isoinfo", "-R", "-i", iso, "-x", "/live/filesystem.squashfs"],
                       stdout=output, check=True)
    root = work / "image"
    subprocess.run(["unsquashfs", "-no-progress", "-strict-errors", "-processors", "2",
                    "-d", root, squash, "opt/agent-garrett", "usr/" + str(DESKTOP)], check=True)
    actual = root / "opt/agent-garrett"
    compare(expected, actual, files)
    if (root / "usr" / DESKTOP).read_bytes() != (expected / DESKTOP).read_bytes():
        raise ValueError("Garrett desktop entry differs from the signed package")


def compare(expected, actual, files):
    # Only inspect paths named by the verified package, including the containing directories.
    for folder in {parent for name in files for parent in name.parents}:
        path = actual / folder
        if path.is_symlink() or set(os.listdir(path)) != set(os.listdir(expected / folder)):
            raise ValueError(f"Unexpected contents in Garrett folder {folder}")
    for name in files:
        path = actual / name
        source = expected / name
        if (path.is_symlink() or not path.is_file()
                or path.stat().st_mode != source.stat().st_mode):
            raise ValueError(f"Invalid file or permissions for {name}")
        with source.open("rb") as before, path.open("rb") as after:
            if hashlib.file_digest(before, "sha256").digest() != hashlib.file_digest(after, "sha256").digest():
                raise ValueError(f"Garrett file {name} is stale or modified. Rebuild the ISO.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install")
    commands.add_parser("verify").add_argument("iso", type=Path)
    args = parser.parse_args()
    os.umask(0o022)
    with tempfile.TemporaryDirectory(prefix="garrett-build-") as temp:
        work = Path(temp)
        tag, bundle, files = prepare(work)
        if args.command == "install":
            shutil.copytree(bundle, "root/opt/agent-garrett")
            print(tag[1:])
        else:
            check_iso(work, args.iso, bundle, files)
            if latest() != tag:
                raise ValueError("Garrett changed during verification. Rebuild the ISO.")
            print(f"Verified Agent Garrett {tag} in {args.iso}")


if __name__ == "__main__":
    main()
