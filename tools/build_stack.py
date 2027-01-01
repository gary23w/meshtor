"""Compile one or more design.json files. Only data crosses into the live image."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
import stacks


def read(file, limit):
    if not file.is_file() or file.stat().st_size > limit:
        raise ValueError("Missing or oversized input: " + file.name)
    with file.open("rb") as f:
        return f.read(limit + 1).decode("utf-8")


def asset(root, field, width, height, lua):
    if type(field) is not dict:
        return field
    name = field.get("asset")
    if (set(field) != {"asset"} or type(name) is not str or
            not re.fullmatch(r"[A-Za-z0-9_-]{1,48}\.(art|lua)", name)):
        raise ValueError("Name an .art file or optional .lua generator beside design.json.")
    file = root / name
    if file.is_symlink():
        raise ValueError("Assets must be regular files.")
    source = read(file, 16384)
    if file.suffix == ".lua":
        if not lua or getattr(os, "geteuid", lambda: 1)() == 0:
            raise ValueError("Review local Lua first. Run the builder as a normal user with --lua.")
        # Trusted generator only. No system libraries in the script's environment.
        wrapper = r"""
local src = io.read("a")
local env = {math=math, pairs=pairs, ipairs=ipairs, tonumber=tonumber,
             width=tonumber(arg[1]), height=tonumber(arg[2])}
local ins = 0
debug.sethook(function()
    ins = ins + 1
    if ins > 1000 then error("generator limit") end
end, "", 1000)
local pixel = assert(load(src, "design", "t", env))()
for y=1,env.height do
    for x=1,env.width do
        local c = pixel(x,y)
        assert(math.type(c) == "integer" and c >= 0 and c <= 3)
        io.write(c)
    end
    io.write("\n")
end
"""
        # Read the script on stdin, independently of the CLI's own Lua source.
        proc = subprocess.run(["lua5.4", "-E", "-e", wrapper.replace("arg[1]", str(width)).replace(
            "arg[2]", str(height)), "-"], input=source.encode(), capture_output=True, timeout=3)
        if proc.returncode:
            raise ValueError("Error in " + name + ": " + proc.stderr[:220].decode(errors="replace"))
        source = proc.stdout.decode("ascii")
    rows = source.splitlines()
    if len(rows) != height or any(len(row) != width or not re.fullmatch("[.0123]+", row) for row in rows):
        raise ValueError(f"{name} must have {height} rows of {width} pixels in .0123")
    return "".join(rows).replace(".", "0")


def compile_design(file, lua=False):
    if file.is_dir():
        file = file / "design.json"
    pack = json.loads(read(file, 32768))
    if type(pack) is not dict:
        raise ValueError("Expected a single design.")
    front = pack.get("front")
    if isinstance(front, dict):
        for key, w, h in (("banner", 24, 12), ("emblem", 8, 8)):
            if key in front:
                front[key] = asset(file.parent, front[key], w, h, lua)
    plugins = pack.get("plugins")
    if isinstance(plugins, dict) and isinstance(plugins.get("challenge"), dict):
        challenge = plugins["challenge"]
        challenge["art"] = asset(file.parent, challenge.get("art"), 8, 8, lua)
    return stacks.validate(pack)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="Design folders or JSON files, default first")
    parser.add_argument("--out", type=Path, required=True, help="Compiled designs.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lua", action="store_true", help="Allow trusted local Lua pixel generators")
    mode.add_argument("--compiled", action="store_true", help="Revalidate one data-only catalog")
    args = parser.parse_args()
    try:
        if args.compiled:
            if len(args.files) != 1:
                raise ValueError("Pass one compiled catalog.")
            packs = json.loads(read(args.files[0], (stacks.MAX_BYTES+1)*stacks.CAPACITY+2))
        else:
            packs = [compile_design(file, args.lua) for file in args.files]
        if type(packs) is not list or not 1 <= len(packs) <= stacks.CAPACITY:
            raise ValueError("Choose 1 to 12 designs.")
        ids = [stacks.identifier(stacks.validate(p)) for p in packs]
        if len(set(ids)) != len(ids):
            raise ValueError("A design was listed twice.")
        if args.out.resolve() in {p.resolve() for p in args.files}:
            raise ValueError("Choose a different output file.")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(stacks.encode(packs))
        for key, pack in zip(ids, packs):
            print(key, len(stacks.encode(pack)), pack["name"])
    except (OSError, ValueError, TypeError, RecursionError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
