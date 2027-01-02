#!/bin/bash
# Make the browser system image from a MeshTor OS release ISO.
#
#   sudo bash tools/web/build_image.sh RELEASE_ISO OUT_DIR
#
# The release root filesystem is repacked without /usr/lib/firmware, which an
# emulated computer does not use, and with stronger compression, so that the
# site fits GitHub Pages. Nothing else changes: the script compares every
# remaining entry with the release before it finishes. The kernel, the initrd
# and the boot menu (grub.cfg, which boot_flags.py reads) are copied from the
# ISO unchanged.
#
# Runs as root so that owners, devices and file capabilities survive the trip.
set -euo pipefail
iso=$(realpath -- "${1:?Usage: build_image.sh RELEASE_ISO OUT_DIR}")
out=$(realpath -m -- "${2:?Usage: build_image.sh RELEASE_ISO OUT_DIR}")
[ "$(id -u)" = 0 ] || { echo "Run as root." >&2; exit 1; }
for cmd in isoinfo unsquashfs mksquashfs genisoimage python3; do
    command -v "$cmd" >/dev/null || { echo "Missing $cmd." >&2; exit 1; }
done
work=$(mktemp -d "${TMPDIR:-/var/tmp}/meshtor-web-image.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$out" "$work/tree/live"

isoinfo -R -i "$iso" -x /live/vmlinuz > "$out/vmlinuz"
isoinfo -R -i "$iso" -x /live/initrd.img > "$out/initrd.img"
isoinfo -R -i "$iso" -x /boot/grub/grub.cfg > "$out/grub.cfg"
isoinfo -R -i "$iso" -x /live/filesystem.squashfs > "$work/release.squashfs"
test -s "$out/vmlinuz" && test -s "$out/initrd.img" && test -s "$out/grub.cfg" && test -s "$work/release.squashfs"

unsquashfs -no-progress -d "$work/root" "$work/release.squashfs" > /dev/null
# Keep -e last: this mksquashfs reads every later argument as an exclude.
mksquashfs "$work/root" "$work/tree/live/filesystem.squashfs" -noappend -comp zstd \
    -Xcompression-level 19 -no-progress -wildcards -e 'usr/lib/firmware/*' > /dev/null
rm -rf -- "$work/root"

xattrs() { unsquashfs -s "$1" | sed -n 's/^Number of xattr ids //p'; }
[ "$(xattrs "$work/release.squashfs")" = "$(xattrs "$work/tree/live/filesystem.squashfs")" ] ||
    { echo "Extended attributes differ from the release." >&2; exit 1; }
unsquashfs -lln "$work/release.squashfs" > "$work/release.list"
unsquashfs -lln "$work/tree/live/filesystem.squashfs" > "$work/web.list"
python3 -I -B - "$work/release.list" "$work/web.list" <<'PY'
import sys

def entries(path):
    out = {}
    for line in open(path, errors="surrogateescape"):
        if " squashfs-root" not in line:
            continue
        head, name = line.rstrip("\n").split(" squashfs-root", 1)
        fields = head.split()
        # type and mode, owner, then size (or major, minor), date, time
        kind, owner, rest = fields[0], fields[1], fields[2:-2]
        if kind.startswith("d"):
            rest = []  # a directory's size is a layout detail
        out[name] = (kind, owner, tuple(rest))
    return out

release, web = entries(sys.argv[1]), entries(sys.argv[2])
dropped = {n for n in release if n.startswith("/usr/lib/firmware/")}
expected = {n: v for n, v in release.items() if n not in dropped}
if expected != web:
    names = sorted(set(expected) ^ set(web)) or sorted(n for n in expected if expected[n] != web[n])
    sys.exit("The repacked filesystem differs from the release: " + ", ".join(names[:10]))
print(f"{len(web)} entries match the release; {len(dropped)} firmware entries left out")
PY

genisoimage -quiet -r -V MESHTOR_LIVE -o "$out/meshtor-web.iso" "$work/tree"
ls -l "$out"
