#!/bin/bash
# Build the template for the browser's storage disk: an empty ext4 filesystem
# that live-boot mounts at /home/user/Storage. Runs as a normal user.
#
#   bash tools/web/make_storage.sh OUT_DIR
#
# The guest disk is sparse. Only the blocks mke2fs wrote are shipped, as
# records of a little-endian u32 block number followed by one 4096-byte block.
set -euo pipefail
out=$(realpath -m -- "${1:?Usage: make_storage.sh OUT_DIR}")
size=$((4 * 1024 * 1024 * 1024))
for cmd in mke2fs fakeroot python3 truncate; do command -v "$cmd" >/dev/null; done
work=$(mktemp -d /tmp/meshtor-storage.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$out" "$work/seed/home/user/Storage"
# live-boot reads this list from a filesystem labelled "persistence" and bind
# mounts each directory from it. Only this one directory persists.
printf '/home/user/Storage\n' > "$work/seed/persistence.conf"
truncate -s "$size" "$work/disk.img"
# uid and gid 1000 are the live "user" account (configure.sh).
fakeroot sh -c '
    chown -R 0:0 "$1/seed"
    chown 1000:1000 "$1/seed/home/user/Storage"
    chmod 755 "$1/seed/home" "$1/seed/home/user"
    chmod 700 "$1/seed/home/user/Storage"
    chmod 644 "$1/seed/persistence.conf"
    mke2fs -q -F -t ext4 -L persistence -m 0 -J size=16 \
        -E lazy_itable_init=1,lazy_journal_init=1,root_owner=0:0 \
        -d "$1/seed" "$1/disk.img"
' sh "$work"
python3 -I -B - "$work/disk.img" "$out" "$size" <<'PY'
import hashlib, json, struct, sys
from pathlib import Path
image, out, size = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
BLOCK = 4096
zero = bytes(BLOCK)
records = bytearray()
count = 0
with open(image, "rb") as f:
    index = 0
    while True:
        block = f.read(BLOCK)
        if not block:
            break
        if block != zero:
            records += struct.pack("<I", index) + block
            count += 1
        index += 1
(out / "template.bin").write_bytes(records)
meta = {"format": 1, "size": size, "block_size": BLOCK, "blocks": count,
        "label": "persistence", "mount": "/home/user/Storage",
        "sha256": hashlib.sha256(records).hexdigest()}
(out / "template.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
print(f"{count} blocks, {len(records)} bytes")
PY
