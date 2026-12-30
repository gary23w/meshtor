#!/bin/bash
# Install the upstream Linux release into a disposable image tree only.
set -euo pipefail
root=${1:?missing image root}
test "$root" = root
test -d "$root/usr/local/bin" && test ! -e "$root/opt/agent-garrett"
version=1.1.78
digest=e9d5a896f0b1ba579f1fa0747c7e4bdda64c38a8d530eecb361e23d172721211
if [[ -n "${GARRETT_ARCHIVE:-}" ]];then
    archive=$GARRETT_ARCHIVE
else
    archive=$(mktemp)
    trap 'rm -f -- "$archive"' EXIT
    curl -qfLsS --proto '=https' --max-time 180 --retry 2 \
        "https://github.com/gary23w/agent-garrett/releases/download/v$version/agent-garrett-$version-linux-x86_64.tar.gz" -o "$archive"
fi
test "$(sha256sum -- "$archive" | cut -d ' ' -f1)" = "$digest"
mkdir -p "$root/opt"
tar --no-same-owner --no-same-permissions -C "$root/opt" -xzf "$archive"
p="$root/opt/agent-garrett"
test -x "$p/lib/agent-garrett/garrett" && test -x "$p/lib/agent-garrett/bin/neuron"
test -f "$p/lib/agent-garrett/LICENSE"
install -Dm644 "$p/share/icons/hicolor/128x128/apps/agent-garrett.png" "$root/usr/share/icons/hicolor/128x128/apps/agent-garrett.png"
install -Dm644 "$p/share/applications/agent-garrett.desktop" "$root/usr/share/applications/agent-garrett.desktop"
ln -s agent-garrett "$root/usr/local/bin/garrett"
printf '%s  %s\n' "$digest" "agent-garrett-$version-linux-x86_64.tar.gz" >"$p/release.sha256"
