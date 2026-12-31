#!/bin/bash
# Install the current signed Linux release into a disposable image tree only.
set -euo pipefail
root=${1:?missing image root}
test "$root" = root
test -d "$root/usr/local/bin" && test ! -e "$root/opt/agent-garrett" || exit 1
version=$(python3 -I -B "$(dirname "$0")/tools/garrett_release.py" install)
p="$root/opt/agent-garrett"
# Run the signed launcher unprivileged inside the image, before sealing it.
actual=$(chroot --userspec=65534:65534 "$root" /usr/bin/env -i PATH=/usr/bin:/bin HOME=/tmp \
    /opt/agent-garrett/bin/agent-garrett --build-version)
[[ "$actual" = "$version" ]] || { echo "Garrett reports $actual, expected $version." >&2; exit 1; }
install -Dm644 "$p/share/applications/agent-garrett.desktop" "$root/usr/share/applications/agent-garrett.desktop"
ln -s agent-garrett "$root/usr/local/bin/garrett"
echo "Bundled Agent Garrett $version."
