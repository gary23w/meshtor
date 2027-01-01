"""Build-time selection and final ISO check for the stable Agent Garrett Linux release."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

REPO = "gary23w/agent-garrett"
SOURCE = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor/agent-garrett.sources"
COMPONENT = r"(?:0|[1-9][0-9]{0,7})"
TAG = rf"v{COMPONENT}\.{COMPONENT}\.{COMPONENT}"
DESKTOP = Path("share/applications/agent-garrett.desktop")
DESK_TAG = "v1.1.80"
DESK_ASSET = "https://github.com/gary23w/meshtor/releases/download/v0.7.2/meshtor-desk-0.7.2-amd64.gz"
DESK_HASH = Path(__file__).with_name("meshtor-desk.sha256")
DESK_BUILD = Path(__file__).resolve().parents[1] / "out/bin/meshtor-desk"
DESK_BINARY = Path("lib/agent-garrett/garrett")
DESK_FILES = (Path("bin/agent-garrett"), Path("lib/agent-garrett/bin/neuron"), Path("lib/agent-garrett/LICENSE"))


def fetch(url, limit):
    return subprocess.check_output([
        "curl", "-qfsSL", "--proto", "=https", "--max-time", "180", "--retry", "2",
        "--max-filesize", str(limit), "-H", "Cache-Control: no-cache", url,
    ])


def stable_release(ref):
    data = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/{ref}", 2_000_000))
    tag = data["tag_name"]
    if data["draft"] is not False or data["prerelease"] is not False or not re.fullmatch(TAG, tag):
        raise ValueError("GitHub did not identify a stable Garrett release")
    names = {asset["name"] for asset in data["assets"]}
    if not names or len(names) != len(data["assets"]) or any(a["state"] != "uploaded" for a in data["assets"]):
        raise ValueError("Incomplete Garrett release assets")
    manifest = f"SHA256SUMS-packages-{tag}.txt"
    required = {manifest, manifest + ".asc", f"agent-garrett-{tag[1:]}-linux-x86_64.tar.gz"}
    if required <= names:
        return tag, True
    # A portable release may precede the Linux packages. An incomplete
    # package upload, including a missing signature, must still stop the build.
    if (f"agent-garrett-{tag}-linux-x86_64.zip" not in names or
            any(n.startswith("SHA256SUMS-packages-") or n.endswith((".deb", ".tar.gz")) for n in names)):
        raise ValueError("Incomplete Garrett Linux package release")
    return tag, False


def linux_candidate(work):
    """Read the signed stable amd64 channel using only MeshTor's embedded key."""
    (work / "lists/partial").mkdir(parents=True)
    empty = work / "empty"
    empty.mkdir()
    config = work / "apt.conf"
    config.write_text(f'Dir::Etc::parts {json.dumps(str(empty))};\nDir::Etc::main "/dev/null";\n')
    options = [
        f"Dir::Etc::sourcelist={SOURCE}", f"Dir::Etc::sourceparts={empty}",
        "Dir::Etc::trusted=-", f"Dir::Etc::trustedparts={empty}",
        f"Dir::State={work}", "Dir::State::status=/dev/null",
        f"Dir::Cache={work}", f"Dir::Log={work}", "APT::Architecture=amd64",
        "Acquire::Languages=none", "Acquire::https::AllowRedirect=false",
        "Acquire::AllowInsecureRepositories=false", "APT::Update::Error-Mode=any",
    ]
    flags = [item for option in options for item in ("-o", option)]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", APT_CONFIG=str(config))
    subprocess.run(["/usr/bin/apt-get", *flags, "-qq", "update"], cwd=work, env=env, timeout=120, check=True)
    entry = subprocess.check_output(["/usr/bin/apt-cache", *flags, "--no-all-versions", "show",
                                     "agent-garrett:amd64"], cwd=work, env=env, timeout=30, text=True)
    rows = [line.split(": ", 1) for line in entry.splitlines() if line and line[0] != " " and ": " in line]
    fields = dict(rows)
    tag = "v" + fields.get("Version", "")
    if (len(rows) != len(fields) or fields.get("Package") != "agent-garrett" or fields.get("Architecture") != "amd64"
            or not re.fullmatch(TAG, tag) or not re.fullmatch("[0-9a-f]{64}", fields.get("SHA256", ""))):
        raise ValueError("Missing signed Garrett amd64 package")
    return tag, fields["SHA256"]


def latest():
    def version(value):
        return tuple(map(int, value[1:].split(".")))

    tag, packaged = stable_release("latest")
    if packaged:
        return tag
    with tempfile.TemporaryDirectory(prefix="garrett-stable-") as temp:
        work = Path(temp)
        linux, digest = linux_candidate(work)
        if not version(DESK_TAG) <= version(linux) < version(tag):
            raise ValueError("Unexpected Garrett stable Linux version")
        if stable_release("tags/" + linux) != (linux, True):
            raise ValueError("Missing matching stable Linux release")
        url = f"https://github.com/{REPO}/releases/download/{linux}/"
        if signed_checksum(work, url, linux, f"agent-garrett_{linux[1:]}_amd64.deb") != digest:
            raise ValueError("Signed Linux index and package manifest disagree")
        print(f"GitHub {tag} has no Linux packages. Verified stable amd64 release {linux}.", file=sys.stderr)
        return linux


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


def verify_desk(path):
    digest = DESK_HASH.read_text().strip()
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o7777 != 0o755:
        raise ValueError("Invalid MeshTor desk executable")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("MeshTor desk differs from the pinned build")


def install_desk(target, bundle):
    """Package our patched desk separately. Never change the signed upstream tree."""
    binary = target / DESK_BINARY
    binary.parent.mkdir(parents=True)
    if DESK_BUILD.exists():
        shutil.copyfile(DESK_BUILD, binary)
    else:
        data = fetch(DESK_ASSET, 64_000_000)
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            binary.write_bytes(stream.read(128_000_000))
            if stream.read(1):
                raise ValueError("Oversized MeshTor desk")
    binary.chmod(0o755)
    verify_desk(binary)
    for name in DESK_FILES:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bundle / name, target / name)


def check_desk(target, bundle):
    verify_desk(target / DESK_BINARY)
    for folder in {p for name in (*DESK_FILES, DESK_BINARY) for p in name.parents}:
        contents = {name.relative_to(folder).parts[0] for name in (*DESK_FILES, DESK_BINARY)
                    if folder in name.parents}
        if (target / folder).is_symlink() or set(os.listdir(target / folder)) != contents:
            raise ValueError("Unexpected MeshTor desk files")
    for name in DESK_FILES:
        src, installed = bundle / name, target / name
        if (installed.is_symlink() or not installed.is_file()
                or installed.stat().st_mode != src.stat().st_mode
                or installed.read_bytes() != src.read_bytes()):
            raise ValueError("MeshTor desk support files differ from the signed package")


def check_iso(work, iso, expected, files):
    # Read only /live/filesystem.squashfs from the ISO, even for a repack of an earlier build.
    squash = work / "filesystem.squashfs"
    with squash.open("wb") as output:
        subprocess.run(["isoinfo", "-R", "-i", iso, "-x", "/live/filesystem.squashfs"],
                       stdout=output, check=True)
    root = work / "image"
    subprocess.run(["unsquashfs", "-no-progress", "-strict-errors", "-processors", "2",
                    "-d", root, squash, "opt/agent-garrett", "opt/meshtor-desk", "usr/" + str(DESKTOP)], check=True)
    actual = root / "opt/agent-garrett"
    compare(expected, actual, files)
    desk = root / "opt/meshtor-desk"
    if (expected / "release.sha256").read_text().strip().endswith(
            f"  agent-garrett-{DESK_TAG[1:]}-linux-x86_64.tar.gz"):
        check_desk(desk, expected)
    elif desk.exists() or desk.is_symlink():
        raise ValueError("Unexpected MeshTor desk version")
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
            if tag == DESK_TAG:
                install_desk(Path("root/opt/meshtor-desk"), bundle)
            print(tag[1:])
        else:
            check_iso(work, args.iso, bundle, files)
            if latest() != tag:
                raise ValueError("Garrett changed during verification. Rebuild the ISO.")
            print(f"Verified Agent Garrett {tag} in {args.iso}")


if __name__ == "__main__":
    main()
