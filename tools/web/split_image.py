#!/usr/bin/env python3
"""Split the browser system image into parts and write its manifest.

The page reads the image through web/image.js, which fetches parts on demand
and checks each against the SHA-256 recorded here.

    python3 -I -B tools/web/split_image.py --iso meshtor-web.iso \
        --kernel vmlinuz --initrd initrd.img --version 0.7.4 \
        --cmdline "$(python3 -I -B tools/web/boot_flags.py grub.cfg page)" --out _site/image
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

CHUNK = 2 * 1024 * 1024


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--iso", required=True, type=Path)
    ap.add_argument("--kernel", required=True, type=Path)
    ap.add_argument("--initrd", required=True, type=Path)
    ap.add_argument("--version", required=True)
    ap.add_argument("--cmdline", required=True, help="kernel command line the page boots with")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--chunk", type=int, default=CHUNK)
    args = ap.parse_args()

    size = args.iso.stat().st_size
    if size % 512 or args.chunk % 512:
        raise SystemExit("The image and the part size must be whole 512-byte sectors.")
    parts = args.out / "parts"
    if parts.exists():
        shutil.rmtree(parts)
    parts.mkdir(parents=True)

    hashes = []
    with open(args.iso, "rb") as f:
        index = 0
        while True:
            block = f.read(args.chunk)
            if not block:
                break
            hashes.append(hashlib.sha256(block).hexdigest())
            (parts / f"{index:05d}.bin").write_bytes(block)
            index += 1

    files = {}
    for key, source, name in (("kernel", args.kernel, "vmlinuz"), ("initrd", args.initrd, "initrd.img")):
        shutil.copyfile(source, args.out / name)
        files[key] = {"file": name, "size": source.stat().st_size, "sha256": digest(source)}

    manifest = {
        "format": 1,
        "version": args.version,
        "cmdline": args.cmdline,
        "size": size,
        "chunk_size": args.chunk,
        "image_sha256": digest(args.iso),
        **files,
        "sha256": hashes,
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"{len(hashes)} parts of {args.chunk} bytes, image {size} bytes")


if __name__ == "__main__":
    main()
