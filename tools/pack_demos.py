"""Build the offline demos from a clean copy of the included design kit."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "rootfs/etc/meshtor-version").read_text(encoding="utf-8").strip()
GALLERY = ROOT / "docs/demos"
ARCHIVE = GALLERY / f"meshtor-demos-{VERSION}.zip"
LIB = "rootfs/usr/local/lib/meshtor"
FONTS = "rootfs/usr/local/share/fonts/meshtor"
# Keep the kit independent of local profiles, build hooks and previous previews.
KIT = {
    "": "LICENSE",
    "tools": "wireframe.py preview.js preview-club.js build_stack.py",
    "profiles/harbour": "design.json ferry.art harbour.art pennant.art",
    "profiles/press": "design.json",
    "profiles/generator": "design.json proof.lua",
    LIB: ("appearance.py cabinet.py desktop_print.py discussions.py durable.py layout.py "
          "stacks.py stamps.json studio.py window_roles.py"),
    f"{LIB}/browser": ("app.js bulletins.css bulletins.js collection.js index.html mark.png "
                       "sites.json studio.css studio.js theme.css workshop.css workshop.js"),
    f"{LIB}/prints": "coast.svg glass.svg train.svg",
    FONTS: "ChakraPetch-Bold.ttf Rajdhani-SemiBold.ttf chakrapetch-OFL.txt rajdhani-OFL.txt",
}


def contents():
    index = (ROOT / "tools/demo-index.html").read_text(encoding="utf-8")
    yield "index.html", index.replace("@VERSION@", VERSION).encode()
    for card in ("breakwater", "last-train", "glasshouse"):
        yield f"postcards/{card}.png", (GALLERY / f"{card}.png").read_bytes()
    yield "design-kit/README.txt", (ROOT / "tools/design-kit.txt").read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        kit = Path(tmp)
        for folder, names in KIT.items():
            (kit / folder).mkdir(parents=True, exist_ok=True)
            for name in names.split():
                path = Path(folder) / name
                data = (ROOT / path).read_bytes()
                (kit / path).write_bytes(data)
                yield "design-kit/" + path.as_posix(), data
        subprocess.run([sys.executable, "-B", "-E", "-s", "-X", "utf8",
                        "tools/wireframe.py"], check=True, cwd=kit)
        for demo in ("studio", "workshop", "designs", "wireframe"):
            name = f"meshtor-{demo}.html"
            yield name, (kit / "out" / name).read_text(encoding="utf-8").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare the archive with a clean build")
    args = parser.parse_args()
    files = dict(contents())
    if args.check:
        with ZipFile(ARCHIVE) as bundle:
            if bundle.namelist() != list(files):
                parser.error("The demo file list changed. Rebuild the archive.")
            for path, data in files.items():
                if bundle.read(path) != data:
                    parser.error(f"Rebuild the demos to update {path}")
        print(f"Verified {len(files)} files in {ARCHIVE.name}")
    else:
        with ZipFile(ARCHIVE, "w") as bundle:
            for name, data in files.items():
                entry = ZipInfo(name)  # Fixed timestamp, permissions and order for repeat builds.
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                bundle.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        print(ARCHIVE)


if __name__ == "__main__":
    main()
