#!/bin/bash
# Run only in a trusted, disposable Linux build environment.
set -euo pipefail
[[ $EUID == 0 && $(uname -sm) == 'Linux x86_64' ]] || {
    echo "Use sudo bash assemble.sh on x86-64 Linux." >&2
    exit 1
}
for cmd in debootstrap unshare mksquashfs unsquashfs isoinfo chroot sha256sum tar curl python3 gpg gpgv cc; do
    command -v "$cmd" >/dev/null
done
export profile=""
if (($#)); then
    [[ $# == 2 && $1 == --profile && -d $2 && -n $2 ]] || {
        echo "Usage: sudo bash assemble.sh [--profile TRUSTED_LOCAL_DIRECTORY]" >&2
        exit 1
    }
    profile=$(realpath -e -- "$2")
fi
cd "$(dirname "$0")"
export src=$PWD bin="$PWD/out/bin"
out="$PWD/out"
version=$(<rootfs/etc/meshtor-version)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Invalid MeshTor OS version" >&2; exit 1; }
iso="meshtor-os-$version-amd64.iso"
for file in live games meshtor; do test -f "$bin/$file"; done
for file in "$iso" SHA256SUMS packages.txt; do
    if [[ -e "$out/$file" || -L "$out/$file" ]]; then
        echo "Move the previous $file out of out/ before rebuilding." >&2
        exit 1
    fi
done
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
umask 022
scratch=$(mktemp -d /var/tmp/meshtor-image.XXXXXXXX)
trap 'rm -rf --one-file-system -- "$scratch"' EXIT
cd "$scratch"

# This namespace must end before compression. No host /dev or /run is copied.
unshare --mount --pid --fork --propagation private bash -eu -o pipefail <<'PREPARE'
debootstrap --arch=amd64 --variant=minbase --include=ca-certificates,debian-archive-keyring --force-check-gpg trixie "$PWD/root" https://deb.debian.org/debian
cat >root/etc/apt/sources.list <<'APT'
deb https://deb.debian.org/debian trixie main non-free-firmware
deb https://deb.debian.org/debian trixie-updates main non-free-firmware
deb https://deb.debian.org/debian-security trixie-security main non-free-firmware
APT
cp -a root tools
inside() {
    local tree="$1"
    mount -t proc proc "$tree/proc"
    mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$tree/sys"
    mkdir -p "$tree/dev/pts" "$tree/run"
    mount -t devpts -o newinstance,ptmxmode=0666 devpts "$tree/dev/pts"
    mount -t tmpfs -o mode=755 tmpfs "$tree/run"
    printf '#!/bin/sh\nexit 101\n' > "$tree/usr/sbin/policy-rc.d"
    chmod 755 "$tree/usr/sbin/policy-rc.d"
}
for tree in root tools; do
    inside "$tree"
    chroot "$tree" apt-get -q update --error-on=any
done
chroot tools apt-get -qy --no-install-recommends install \
    grub-pc-bin grub-efi-amd64-bin grub-common xorriso mtools dosfstools
chroot root apt-get -qy --no-install-recommends install \
    linux-image-amd64 live-boot live-boot-initramfs-tools initramfs-tools systemd-sysv \
    dbus-user-session kmod udev libpam-systemd network-manager \
    wpasupplicant nftables xserver-xorg-core xserver-xorg-input-libinput xserver-xorg-video-fbdev \
    xserver-xorg-video-vesa xserver-xorg-video-vmware xinit xauth x11-xserver-utils \
    xterm openbox tint2 fonts-dejavu-core fonts-liberation \
    python3 python3-cryptography python3-tk iproute2 procps less \
    wireless-regdb firmware-iwlwifi firmware-realtek firmware-atheros firmware-brcm80211 \
    dbus-x11 kbd console-setup-linux polkitd rfkill \
    python3-gi gir1.2-gtk-3.0 gir1.2-wnck-3.0 gir1.2-webkit2-4.1 bubblewrap xdg-dbus-proxy curl zstd xserver-xorg-video-all xfonts-base \
    gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav \
    fonts-noto-core fonts-croscore librsvg2-bin sgt-puzzles luanti luanti-game-minetest pcmanfm mousepad \
    python3-venv python3-pip nano unzip zip xz-utils git htop \
    man-db file jq wget openssl xdg-utils xclip bash-completion \
    cryptsetup-initramfs cryptsetup-bin systemd-cryptsetup grub2-common grub-pc-bin \
    grub-efi-amd64-bin dosfstools e2fsprogs gdisk fdisk squashfs-tools \
    sudo i3lock xss-lock console-setup whiptail \
    geany neovim python3-msgpack xfce4-terminal xarchiver galculator atril at-spi2-core orca python3-gi-cairo \
    libglib2.0-bin alsa-utils pipewire-audio pipewire-bin wireplumber pavucontrol sound-theme-freedesktop firmware-amd-graphics \
    firmware-intel-graphics firmware-nvidia-graphics firmware-mediatek mesa-utils xinput x11-utils fonts-dejavu-extra \
    libgl1-mesa-dri libglx-mesa0 libegl-mesa0 libsdl2-2.0-0 python3-opengl \
    speech-dispatcher-espeak-ng libatk-adaptor mesa-vulkan-drivers vulkan-tools joystick \
    jstest-gtk tcc libc6-dev make libgtk-3-bin wmctrl \
    librsvg2-common adwaita-icon-theme-legacy scrot fonts-noto-color-emoji ristretto
# Include security updates for packages originally installed by debootstrap.
chroot root apt-get -qy --no-install-recommends --with-new-pkgs upgrade
test -x root/usr/games/luanti
test -s root/usr/share/luanti/games/minetest_game/game.conf
chroot root /usr/games/luanti --gameid list 2>&1 | grep -Fx minetest
test ! -e root/etc/meshtor-image-build
test ! -e root/usr/local/lib/meshtor/live
mkdir -p root/usr/local/lib/meshtor root/usr/local/share
touch root/etc/meshtor-image-build
# Developer bytecode can contain build paths and stale modules.
tar --exclude='__pycache__' --exclude='*.py[co]' -C "$src/rootfs" -cf - . |
    tar --no-same-owner --no-same-permissions --no-overwrite-dir -C root -xf -
bash "$src/install-garrett.sh" root
# Build for baseline amd64 with the build host's compiler. No toolchain or
# executable stack is needed to load the weather simulation in the live OS.
cc -O2 -fPIC -shared -Wl,-z,noexecstack -o root/usr/local/lib/meshtor/storm.so \
    "$src/rootfs/usr/local/lib/meshtor/storm.c" -lm
chmod 644 root/usr/local/lib/meshtor/storm.so
cp "$src/configure.sh" root/tmp/image-config
install -m755 "$bin/meshtor" root/usr/local/lib/meshtor/meshtor
install -m755 "$bin/live" root/usr/local/lib/meshtor/live
install -m755 "$bin/games" root/usr/local/bin/sunless
if [[ -n "$profile" ]]; then
    bash "$src/tools/apply_profile.sh" "$src" "$profile" root prepare
fi
chroot root /bin/bash /tmp/image-config > config.log 2>&1 || { tail -15 config.log;exit 1; }
tail -5 config.log
rm -f root/tmp/image-config
if [[ -n "$profile" ]]; then
    bash "$src/tools/apply_profile.sh" "$src" "$profile" root finish
fi
cp "$src/grub.cfg" ./grub.cfg
mkdir -p tools/image/live tools/image/boot/grub
cp ./grub.cfg tools/image/boot/grub/grub.cfg
cp root/boot/vmlinuz-*-amd64 tools/image/live/vmlinuz
cp root/boot/initrd.img-*-amd64 tools/image/live/initrd.img
PREPARE

mksquashfs root tools/image/live/filesystem.squashfs -noappend -comp zstd -Xcompression-level 8 -processors 3 -no-progress \
    -e var/lib/apt/lists var/cache/apt var/log/apt var/log/dpkg.log var/log/alternatives.log \
    var/log/bootstrap.log var/log/fontconfig.log var/log/lastlog var/log/wtmp var/log/btmp var/log/journal var/log/installer > squash.log 2>&1 || { tail -12 squash.log;exit 1; }
chroot tools grub-mkrescue -o /meshtor-live.iso /image -- -volid MESHTOR_LIVE > grub.log 2>&1 || { tail -12 grub.log;exit 1; }
tail -4 grub.log
# Check the finished image against a fresh release lookup before exporting any files.
python3 -I -B "$src/tools/garrett_release.py" verify tools/meshtor-live.iso
ls -lh tools/meshtor-live.iso
sha256sum tools/meshtor-live.iso
install -m 0644 tools/meshtor-live.iso "$out/$iso"
install -m 0644 root/usr/local/share/packages.txt "$out/packages.txt"
cd "$out"
sha256sum "$iso" > SHA256SUMS
sha256sum --check SHA256SUMS
