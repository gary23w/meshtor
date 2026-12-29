#!/bin/bash
# This script is executed in the isolated Debian image tree.
set -euo pipefail
test -e /etc/meshtor-image-build
export DEBIAN_FRONTEND=noninteractive
groupadd --system --gid 731 meshdesk
useradd -r -u 731 -g meshdesk -d /run/meshtor/private -s /usr/sbin/nologin meshnet
useradd -r -u 732 -g meshdesk -d /run/mesh-tools/private -s /usr/sbin/nologin meshcli
useradd -m -u 1000 -U -G meshdesk,netdev,audio,video -s /bin/bash user
passwd -l root
passwd -l user
for name in serve connect keygen bench host play directory find room;do ln -s meshtor "/usr/local/bin/$name";done
install -d /usr/share/firefox-esr/distribution
install -m 644 /etc/firefox/policies/policies.json /usr/share/firefox-esr/distribution/policies.json
mkdir -p /etc/polkit-1/rules.d
printf '%s\n' 'polkit.addRule(function(a,s){ if(s.user==="user" && s.active && s.local && ["org.freedesktop.NetworkManager.network-control","org.freedesktop.NetworkManager.enable-disable-wifi","org.freedesktop.NetworkManager.settings.modify.own","org.freedesktop.NetworkManager.settings.modify.system","org.freedesktop.login1.power-off"].indexOf(a.id)!==-1) return polkit.Result.YES; });' > /etc/polkit-1/rules.d/45-live-network.rules
chmod 755 /usr/local/bin/* /usr/local/lib/meshtor/*
chmod 644 /usr/local/lib/meshtor/browser/*
chmod 700 /usr/local/lib/meshtor/owner
install -d /usr/share/pixmaps
for size in 16 32 48 64 128 256; do
    target=/usr/share/icons/hicolor/${size}x${size}/apps
    install -d "$target"
    rsvg-convert -w "$size" -h "$size" /usr/share/icons/hicolor/scalable/apps/meshtor.svg > "$target/meshtor.png"
done
ln -s /usr/share/icons/hicolor/128x128/apps/meshtor.png /usr/share/pixmaps/meshtor.png
install -d -m 700 -o user -g user /home/user/Downloads /home/user/Documents
systemctl enable nftables NetworkManager meshtor mesh-tools mesh-pages meshtor-test meshtor-owner getty@tty1
systemctl set-default graphical.target
systemctl mask systemd-timesyncd.service systemd-resolved.service apt-daily.timer apt-daily-upgrade.timer systemd-networkd.service systemd-networkd.socket systemd-random-seed.service
printf 'nameserver 127.0.0.1\noptions timeout:10 attempts:1\n' >/etc/resolv.conf
printf 'MeshTor OS - Live session\n' > /etc/issue
printf 'MeshTor OS - chat   friends   share   games   apps   tools   web   dns   proxies   wifi   status\n' > /etc/motd
apt-get clean
: > /etc/machine-id
rm -f /var/lib/dbus/machine-id /var/lib/systemd/random-seed /usr/sbin/policy-rc.d /etc/meshtor-image-build
ln -s /etc/machine-id /var/lib/dbus/machine-id
dpkg-query -W -f='${Package} ${Version}\n' > /usr/local/share/packages.txt
# Own our theme so package updates cannot restore the circled close glyph.
cp -a /usr/share/themes/Breeze-ob /usr/share/themes/MeshTor
theme=/usr/share/themes/MeshTor/openbox-3
for glyph in close close_hover close_pressed; do
    install -m644 /usr/local/share/meshtor/close.xbm "$theme/$glyph.xbm"
done
cat >>"$theme/themerc" <<'THEME'

window.active.button.close.hover.image.color: #ffac99
window.active.button.close.pressed.image.color: #ff806c
window.inactive.button.close.unpressed.image.color: #536878
window.inactive.button.close.hover.image.color: #af3e32
window.inactive.button.close.pressed.image.color: #852c22
THEME
sed -i -e 's@<name>Clearlooks</name>@<name>MeshTor</name>@' -e 's@<number>4</number>@<number>1</number>@' -e '/^<applications>$/a\  <application class="MeshHome"><decor>no</decor><position force="yes"><x>center</x><y>center</y></position></application>' /etc/xdg/openbox/rc.xml
