#!/bin/bash
# Build the browser emulator from its pinned source with the MeshTor patch.
#
#   bash tools/web/build_emulator.sh OUT_DIR [WORK_DIR]
#
# Needs git, make, clang (with the wasm32 target), cargo with the
# wasm32-unknown-unknown target, java, node and wget. The emulator's Makefile
# downloads the Closure Compiler it is built with.
set -euo pipefail
repo=https://github.com/portlandhodl/v86_64.git
commit=9f197194f4bb975d863c360f5099458d3d596102
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
out=$(realpath -m -- "${1:?Usage: build_emulator.sh OUT_DIR [WORK_DIR]}")
work=$(realpath -m -- "${2:-$here/../../build/web/v86_64}")
for cmd in git make clang cargo java node wget; do
    command -v "$cmd" >/dev/null || { echo "Missing $cmd." >&2; exit 1; }
done

if [ ! -d "$work/.git" ]; then
    git init -q "$work"
    git -C "$work" remote add origin "$repo"
fi
if ! git -C "$work" cat-file -e "$commit^{commit}" 2>/dev/null; then
    git -C "$work" fetch -q --depth 1 origin "$commit"
fi
git -C "$work" checkout -q --force --detach "$commit"
test "$(git -C "$work" rev-parse HEAD)" = "$commit"
git -C "$work" apply "$here/v86_64.patch"
# The same build wherever it runs: no debug information, which would carry the
# build folder's path, and no wasm-opt pass, which depends on what is installed.
make -C "$work" STRIP_DEBUG=true WASM_OPT=false build/libv86.mjs build/v86.wasm

mkdir -p "$out"
install -m 644 "$work/build/libv86.mjs" "$work/build/v86.wasm" \
    "$work/bios/seabios.bin" "$work/bios/vgabios.bin" \
    "$work/LICENSE" "$work/bios/COPYING.LESSER" "$out/"
install -m 644 "$here/v86_64.patch" "$out/meshtor.patch"
cat > "$out/SOURCE.txt" <<EOF
Emulator: v86_64, a 64-bit fork of v86
Source:   ${repo%.git}
Commit:   $commit
Changes:  meshtor.patch, in this folder
License:  BSD 2-Clause, see LICENSE

libv86.mjs and v86.wasm are built from that commit with the patch applied.

seabios.bin and vgabios.bin are copied unchanged from the bios folder of that
commit. That folder's fetch-and-build-seabios.sh builds them from SeaBIOS
(https://git.seabios.org/seabios.git) with seabios.config. SeaBIOS is under
the GNU LGPL, see COPYING.LESSER.
EOF
