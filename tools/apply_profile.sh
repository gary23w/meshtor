#!/bin/bash
# Run only on a builder you trust. A profile has the same privileges as assemble.sh.
set -euo pipefail
src=$1 profile=$2 root=$3 phase=$4
lib="$root/usr/local/lib/meshtor"
if [[ $phase == prepare ]]; then
    if [[ -f "$profile/packages.txt" ]]; then
        packages=()
        while IFS= read -r name || [[ -n "$name" ]]; do
            name=${name%$'\r'}
            [[ -z "$name" || "$name" == '#'* ]] && continue
            [[ $name =~ ^[a-z0-9][a-z0-9+.-]+$ ]] || { echo "Invalid package name" >&2; exit 1; }
            packages+=("$name")
        done <"$profile/packages.txt"
        if ((${#packages[@]})); then
            chroot "$root" apt-get -qy --no-install-recommends install -- "${packages[@]}"
        fi
    fi
    if [[ -d "$profile/rootfs" ]]; then
        tar --exclude='__pycache__' --exclude='*.py[co]' -C "$profile/rootfs" -cf - . |
            tar --no-same-owner --no-overwrite-dir -C "$root" -xf -
    fi
    if [[ -f "$profile/designs.json" ]]; then
        python3 -I -B "$src/tools/build_stack.py" --compiled "$profile/designs.json" --out "$lib/designs.json"
    elif [[ -f "$profile/design.json" ]]; then
        python3 -I -B "$src/tools/build_stack.py" "$profile/design.json" --out "$lib/designs.json"
    fi
elif [[ $phase != finish ]]; then
    exit 1
fi
if [[ -f "$profile/$phase.sh" ]]; then
    chroot "$root" /bin/bash -eu -o pipefail -s <"$profile/$phase.sh"
fi
if [[ $phase == finish ]]; then
    chroot "$root" dpkg-query -W -f='${Package} ${Version}\n' > "$root/usr/local/share/packages.txt"
fi
