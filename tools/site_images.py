#!/usr/bin/env python3
"""Print the opt-in header and fallback CSS for public static site assets."""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import webassets
import asset_formats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="HTTPS or v3 onion site origin with no path")
    parser.add_argument("files", nargs="+", type=Path, help="PNG, JPEG, WebP, static AVIF or restricted CSS in publication order")
    args = parser.parse_args()
    try:
        root = webassets.origin(args.origin)
        if len(args.files) > webassets.COUNT:
            raise ValueError("Choose up to eight files.")
        blobs = []
        remaining = webassets.LIMIT
        for path in args.files:
            if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.(?:png|jpe?g|avif|webp|css)", path.name, re.I):
                raise ValueError("Use simple asset filenames.")
            with path.open("rb") as stream:
                blob = stream.read(remaining + 1)
            remaining -= len(blob)
            if remaining < 0 or asset_formats.kind(blob) != path.suffix[1:].lower().replace("jpg","jpeg"):
                raise ValueError("Check the file type and 1 MiB total size limit.")
            blobs.append(blob)
        record = dict(origin=root, sizes=list(map(len, blobs)))
        list(webassets.split(record, b"".join(blobs)))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    token = webassets.token(root, blobs)
    print(webassets.header_name(token) + ":", token)
    print()
    for i, (path, image) in enumerate(zip(args.files, blobs), 1):
        kind = asset_formats.kind(image)
        if kind != "css":
            print(f'.tile{i} {{ background-image: var(--meshtor-{kind}-{webassets.digest(image)}, url("/{path.name}")); }}')


if __name__ == "__main__":
    main()
