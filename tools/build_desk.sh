#!/bin/bash
# Rebuild the MeshTor desktop from the same upstream sources as the Linux package.
set -euo pipefail
[[ $EUID != 0 && $(uname -sm) == 'Linux x86_64' ]] || { echo "Run as a regular Linux x86-64 user." >&2; exit 1; }
repo=${1:?Supply a local Agent Garrett Git checkout}
zig=${ZIG:-zig}
[[ $("$zig" version) == 0.16.0 ]] || { echo 'Use Zig 0.16.0.' >&2; exit 1; }
base=a487d0bfdf8082f0d6e624a40b1d56335614a50e
project=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d /tmp/meshtor-desk.XXXXXXXX)
trap 'rm -rf --one-file-system -- "$work"' EXIT
git -C "$repo" archive "$base" -- LICENSE README.md PLUGINS.md build.zig build.zig.zon bin desk docs extension packaging scripts src vendor web prompts |
    tar -xf - -C "$work"
cd "$work"
patch --batch --fuzz=0 -p1 < "$project/tools/meshtor-desk.patch"
# A prepared dependency directory avoids downloading Zig packages on offline builders.
if [[ -n ${GARRETT_ZIG_PACKAGES:-} ]]; then
    ln -s "$GARRETT_ZIG_PACKAGES" zig-pkg
fi
flags=(--release=fast -j3)
if [[ -n ${GARRETT_PREFIX:-} ]]; then flags+=(--search-prefix "$GARRETT_PREFIX"); fi
"$zig" build "${flags[@]}"
test "$(zig-out/bin/garrett --build-version)" = 1.1.79
install -Dm755 zig-out/bin/garrett "$project/out/bin/meshtor-desk"
sha256sum "$project/out/bin/meshtor-desk"
