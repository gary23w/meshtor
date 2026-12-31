#!/usr/bin/env python3
"""Prepare and check opt-in website packs offline. No website is contacted."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import webassets
import asset_formats


def build(origin, paths, public_path="/"):
    root = webassets.origin(origin)
    if not 1 <= len(paths) <= webassets.COUNT:
        raise ValueError("Choose one to eight files.")
    if not re.fullmatch(r"/(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]*/)*", public_path):
        raise ValueError("Use a site-relative directory such as /images/.")
    if len({path.name for path in paths}) != len(paths):
        raise ValueError("Use distinct public filenames.")
    blobs, styles = [], []
    remaining = webassets.LIMIT
    for i, path in enumerate(paths, 1):
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.(?:png|jpe?g|avif|webp|css)", path.name, re.I):
            raise ValueError("Use simple asset filenames.")
        if not path.is_file():
            raise ValueError("Expected a regular public file.")
        with path.open("rb") as stream:
            blob = stream.read(remaining + 1)
        remaining -= len(blob)
        if remaining < 0:
            raise ValueError("Keep the total size within 1 MiB.")
        kind = asset_formats.kind(blob)
        if kind != path.suffix[1:].lower().replace("jpg", "jpeg"):
            raise ValueError("File type does not match extension.")
        blobs.append(blob)
        if kind != "css":
            name = f"--meshtor-{kind}-{webassets.digest(blob)}"
            styles.append(f'.tile{i} {{ background-image: var({name}, url("{public_path}{path.name}")); }}')
    return artifacts(root, blobs, "".join(rule + "\n" for rule in styles))


def artifacts(root, blobs, css):
    token = webassets.token(root, blobs)
    header = webassets.header_name(token) + ": " + token
    bundle = dict(format="meshtor-site-1", origin=root, token=token,
                  files=[base64.b64encode(blob).decode("ascii") for blob in blobs])
    return {"site.mtpack": json.dumps(bundle, separators=(",", ":")) + "\n",
            "meshtor.css": css,
            "meshtor.headers": header + "\n"}


def sites(origin, paths, public_path, mirrors):
    """Use one input snapshot. Every mirror must approve its own token."""
    if len(mirrors) > 8:
        raise ValueError("Choose at most eight mirrors.")
    roots = [webassets.origin(name) for name in [origin, *mirrors]]
    if len(set(roots)) != len(roots):
        raise ValueError("Choose distinct site origins.")
    main = build(roots[0], paths, public_path)
    yield ".", roots[0], main
    if mirrors:
        blobs = webassets.decode(json.loads(main["site.mtpack"])["files"])
        for n, root in enumerate(roots[1:], 1):
            yield f"mirror-{n}", root, artifacts(root, blobs, main["meshtor.css"])


def write_outputs(directory, files, check, inputs=()):
    # Only the three named files are build products. Do not touch unrelated
    # output, the web server's configuration or a site's cache directives.
    if check:
        for name, text in files.items():
            path = directory / name
            if not path.is_file() or path.stat().st_size != len(text) or path.read_bytes() != text.encode("ascii"):
                raise ValueError("Missing or stale output " + name)
        return
    sources = {path.resolve() for path in inputs}
    if any((directory / name).resolve() in sources for name in files):
        raise ValueError("Choose an output directory separate from the input files.")
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        path = None
        try:
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as out:
                path = Path(out.name)
                out.write(text.encode("ascii"))
            os.replace(path, directory / name)
        finally:
            if path is not None:
                path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="HTTPS or v3 onion origin with no path")
    parser.add_argument("files", nargs="+", type=Path, help="Public PNG, JPEG, WebP, static AVIF or restricted CSS in order")
    parser.add_argument("--public-path", default="/", help="Directory used by ordinary image fallbacks")
    parser.add_argument("--mirror", action="append", default=[], metavar="ORIGIN",
                        help="Additional public HTTPS or v3 onion origin with the same files (repeatable)")
    parser.add_argument("--output", type=Path, help="Write site.mtpack, meshtor.css and meshtor.headers here")
    parser.add_argument("--check", action="store_true", help="Verify the three outputs without writing")
    args = parser.parse_args()
    if (args.check or args.mirror) and not args.output:
        parser.error("--check and --mirror require --output")
    try:
        for name, root, files in sites(args.origin, args.files, args.public_path, args.mirror):
            if args.output:
                directory = args.output / name
                if name != "." and directory.is_symlink():
                    raise ValueError("Use a real directory for mirror output.")
                write_outputs(directory, files, args.check, args.files)
            if args.mirror:
                print(f"{name}  {root}")
            print(files["meshtor.headers"] + "\n" + files["meshtor.css"], end="")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
