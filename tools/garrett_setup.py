"""Build the one-time MeshTor OS 0.6.0 compatibility package for the download page."""
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

LIB = Path("/usr/local/lib/meshtor")
# Exact files from the public 0.6.0 ISO. Never replace a customized browser or launcher.
STOCK = {
    "garrett_host.py": "8c926f01c112f3f6a1d92616a08c300187f9302a533faee73b1a97b529d9a84d",
    "web.py": "2bdc33bab396a5286640fb559d0766db338c434c1715f6c6bd6ed366d026adf9",
}
FILES = ("agent-garrett.sources", "garrett_update.py", *STOCK)


def build(output):
    source = Path(__file__).resolve()
    lib = source.parents[1] / "rootfs" / LIB.relative_to("/")
    # The 0.6.0 account window still calls make_view(simple=...). A 0.6.1
    # browser by itself would break sign-in on the original installation.
    if sha256((lib / "web.py").read_bytes()).hexdigest() != (
            "48e9364dfc899b13345b6c7c4bc999083e6e9b289775673adde9ea5fb23fa6dc"):
        raise SystemExit("Build the original 0.6.0 setup package from commit c07d38b.")
    with ZipFile(output, "w") as archive:
        for name in ("__main__.py", *FILES):
            data = (source if name == "__main__.py" else lib / name).read_bytes()
            if name.endswith(".py"):
                compile(data, name, "exec")
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    print(sha256(output.read_bytes()).hexdigest(), output)


def enable(package, lib):
    # Stage everything before touching the installation. Dependencies go in first.
    with ZipFile(package) as archive, tempfile.TemporaryDirectory(dir=lib) as temp:
        pending = []
        for name in FILES:
            target = lib / name
            data = archive.read(name)
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise SystemExit("Unexpected MeshTor file. Setup stopped.")
            current = target.read_bytes() if target.exists() else None
            if current == data:
                continue
            if (name in STOCK and (not current or sha256(current).hexdigest() != STOCK[name])
                    or name not in STOCK and current is not None):
                raise SystemExit("Setup requires the original MeshTor OS 0.6.0 files.")
            staged = Path(temp) / name
            staged.write_bytes(data)
            staged.chmod(0o644)
            pending.append((staged, target))
        for staged, target in pending:
            staged.replace(target)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--build"] and len(sys.argv) == 3:
        build(Path(sys.argv[2]))
    elif (len(sys.argv) == 1 and os.geteuid() == 0 and Path("/etc/meshtor-installed").is_file()
          and Path("/opt/agent-garrett/release.sha256").is_file() and LIB.is_dir()):
        enable(Path(sys.argv[0]), LIB)
        print("Garrett upgrades enabled. Reopen MeshTor Web to use the download page button.")
    else:
        raise SystemExit("One-time setup is for owners of installed MeshTor OS 0.6.0 systems.")
