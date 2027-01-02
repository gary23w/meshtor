#!/bin/bash
# Assemble the static site that runs MeshTor OS in a browser.
#
#   bash tools/web/build_site.sh VERSION EMULATOR_DIR IMAGE_DIR SITE_DIR
#
# EMULATOR_DIR comes from build_emulator.sh and IMAGE_DIR from build_image.sh.
# Serve SITE_DIR over HTTPS, or from localhost, with any static file server.
set -euo pipefail
version=${1:?Usage: build_site.sh VERSION EMULATOR_DIR IMAGE_DIR SITE_DIR}
emulator=$(realpath -- "${2:?}")
image=$(realpath -- "${3:?}")
site=$(realpath -m -- "${4:?}")
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/../.." && pwd)

rm -rf -- "$site"
mkdir -p "$site/emulator" "$site/image" "$site/storage"
install -m 644 "$repo"/web/* "$site/"
install -m 644 "$repo/docs/meshtor.png" "$site/meshtor.png"
install -m 644 "$emulator"/* "$site/emulator/"
cmdline=$(python3 -I -B "$here/boot_flags.py" "$image/grub.cfg" page)
python3 -I -B "$here/split_image.py" --iso "$image/meshtor-web.iso" --kernel "$image/vmlinuz" \
    --initrd "$image/initrd.img" --version "$version" --cmdline "$cmdline" --out "$site/image"
bash "$here/make_storage.sh" "$site/storage"
du -sh "$site"
