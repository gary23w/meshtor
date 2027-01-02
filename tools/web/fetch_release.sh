#!/bin/bash
# Download a MeshTor OS release ISO for the browser build and check it.
#
#   tools/web/fetch_release.sh OUT_DIR [TAG]
#
# Without TAG it takes the latest release. It needs the GitHub CLI (gh). The
# ISO must match the release's SHA256SUMS. When docs/installation.md in this
# checkout describes the same release, the ISO must also match the SHA-256
# printed there. OUT_DIR gets the ISO and a file named version.
set -euo pipefail

out=${1:?Usage: fetch_release.sh OUT_DIR [TAG]}
tag=${2:-}
here=$(cd "$(dirname "$0")" && pwd)
repo=${GITHUB_REPOSITORY:-gary23w/meshtor}

if [ -z "$tag" ]; then
    tag=$(gh release view --repo "$repo" --json tagName --jq .tagName)
fi
if ! [[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Release tag '$tag' is not of the form v1.2.3." >&2
    exit 1
fi
version=${tag#v}
iso="meshtor-os-$version-amd64.iso"

mkdir -p "$out"
gh release download "$tag" --repo "$repo" --dir "$out" --clobber --pattern "$iso" --pattern SHA256SUMS
test -s "$out/$iso" && test -s "$out/SHA256SUMS"

# SHA256SUMS has one "<digest>  <file>" line for each file.
digest=$(awk -v name="$iso" '{ file = $2; sub(/^\*/, "", file) } file == name { print $1 }' "$out/SHA256SUMS")
if ! [[ $digest =~ ^[0-9a-f]{64}$ ]]; then
    echo "SHA256SUMS of $tag does not list exactly one SHA-256 for $iso." >&2
    exit 1
fi
(cd "$out" && echo "$digest  $iso" | sha256sum --check -)

guide=$(cat "$here/../../docs/installation.md")
if [[ $guide == *"$iso"* ]]; then
    if [[ ${guide,,} != *"$digest"* ]]; then
        echo "docs/installation.md describes $iso with a different SHA-256 than the release." >&2
        exit 1
    fi
    echo "SHA-256 matches docs/installation.md."
else
    echo "docs/installation.md does not describe $iso, so it was not compared."
fi

printf '%s\n' "$version" > "$out/version"
echo "MeshTor OS $version: $out/$iso"
