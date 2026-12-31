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
# Live, non-administrator account only. Installation replaces this password.
printf '%s\n' 'user:meshtor' | chpasswd
for name in serve connect keygen bench host play directory find room;do ln -s meshtor "/usr/local/bin/$name";done
# Apply the same proxy restrictions if the owner later adds Firefox ESR.
install -d /usr/share/firefox-esr/distribution
install -m 644 /etc/firefox/policies/policies.json /usr/share/firefox-esr/distribution/policies.json
mkdir -p /etc/polkit-1/rules.d
printf '%s\n' 'polkit.addRule(function(a,s){ if(s.user==="user" && s.active && s.local && ["org.freedesktop.NetworkManager.network-control","org.freedesktop.NetworkManager.enable-disable-wifi","org.freedesktop.NetworkManager.settings.modify.own","org.freedesktop.NetworkManager.settings.modify.system","org.freedesktop.login1.power-off"].indexOf(a.id)!==-1) return polkit.Result.YES; });' > /etc/polkit-1/rules.d/45-live-network.rules
chmod 755 /usr/local/bin/* /usr/local/lib/meshtor/*
chmod 644 /usr/local/lib/meshtor/browser/* /usr/local/lib/meshtor/garrett_plugin.lua
chmod 755 /usr/local/lib/meshtor/garrett_open/xdg-open
update-alternatives --install /usr/bin/x-www-browser x-www-browser /usr/local/bin/web 200
update-alternatives --install /usr/bin/gnome-www-browser gnome-www-browser /usr/local/bin/web 200
python3 -I -c 'import gi; gi.require_version("WebKit2", "4.1"); from gi.repository import WebKit2'
python3 -I -B -c 'import ctypes, cairo, OpenGL.GL, gi; ctypes.CDLL("libSDL2-2.0.so.0"); gi.require_version("Gtk", "3.0"); from gi.repository import Gtk; assert Gtk.GLArea'
test -x /usr/local/bin/rain
for tool in xrandr wpctl pw-dump pw-play pavucontrol; do command -v "$tool" >/dev/null; done
test -s /usr/share/sounds/freedesktop/stereo/audio-test-signal.oga
chmod 700 /usr/local/lib/meshtor/owner /usr/local/lib/meshtor/install-pack
install -d /usr/share/pixmaps
for size in 16 32 48 64 128 256; do
    target=/usr/share/icons/hicolor/${size}x${size}/apps
    install -d "$target"
    # Keep the silhouette transparent. A narrow rim follows the alpha
    # contour so its black coat is still legible on both dark panels.
    printf '<svg width="128" height="128" viewBox="0 0 128 128" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
      <defs><filter id="rim"><feComponentTransfer in="SourceAlpha"><feFuncA type="discrete" tableValues="0 0 1 1 1"/></feComponentTransfer>
        <feMorphology operator="dilate" radius="2.5"/><feGaussianBlur stdDeviation="0.65" result="edge"/>
        <feFlood flood-color="#eee8df"/><feComposite in2="edge" operator="in"/>
        <feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
      </filter></defs>
      <image x="4" y="4" width="120" height="120" filter="url(#rim)" xlink:href="data:image/png;base64,%s"/></svg>' \
        "$(base64 -w0 /usr/local/share/meshtor/agent-garrett.png)" | \
        rsvg-convert -w "$size" -h "$size" > "$target/agent-garrett.png"
    rsvg-convert -w "$size" -h "$size" /usr/share/icons/hicolor/scalable/apps/meshtor.svg > "$target/meshtor.png"
done
ln -s /usr/share/icons/hicolor/128x128/apps/meshtor.png /usr/share/pixmaps/meshtor.png
sed -e 's/#ff6a1f/#6de4c0/g;s/#ffad55/#a4ffe2/g;s/#ff4517/#32ba9a/g' \
    /usr/share/icons/hicolor/scalable/apps/meshtor.svg | rsvg-convert -w 128 -h 128 >/usr/share/pixmaps/meshtor-standard.png
sed -e 's/#ff6a1f/#ffffff/g;s/#ffad55/#dddddd/g;s/#ff4517/#aaaaaa/g' \
    /usr/share/icons/hicolor/scalable/apps/meshtor.svg | rsvg-convert -w 128 -h 128 >/usr/share/pixmaps/meshtor-garrett.png
install -d -m 700 -o user -g user /home/user/Downloads /home/user/Documents
systemctl enable nftables NetworkManager meshtor mesh-tools mesh-pages meshtor-test meshtor-owner getty@tty1
systemctl set-default graphical.target
systemctl mask systemd-timesyncd.service systemd-resolved.service apt-daily.timer apt-daily-upgrade.timer systemd-networkd.service systemd-networkd.socket systemd-random-seed.service
printf 'nameserver 127.0.0.1\noptions timeout:10 attempts:1\n' >/etc/resolv.conf
cat >/etc/issue <<'BANNER'

   [M]  MeshTor OS    LIVE SESSION

        Username    user
        Password    meshtor

   The password is public. Changes disappear at shutdown.
   Use Owner session at boot for temporary root access.

BANNER
printf 'MeshTor OS - chat   friends   share   games   apps   tools   web   dns   proxies   wifi   status\n' > /etc/motd
apt-get clean
: > /etc/machine-id
rm -f /var/lib/dbus/machine-id /var/lib/systemd/random-seed /usr/sbin/policy-rc.d /etc/meshtor-image-build
ln -s /etc/machine-id /var/lib/dbus/machine-id
dpkg-query -W -f='${Package} ${Version}\n' > /usr/local/share/packages.txt
# Own the window masks so a theme upgrade cannot restore circular buttons.
cp -a /usr/share/themes/Breeze-ob /usr/share/themes/MeshTor
theme=/usr/share/themes/MeshTor/openbox-3
for glyph in close close_hover close_pressed; do
    install -m644 /usr/local/share/meshtor/close.xbm "$theme/$glyph.xbm"
done
for glyph in iconify max max_toggled; do
    for state in hover pressed; do
        install -m644 "$theme/$glyph.xbm" "$theme/${glyph}_$state.xbm"
    done
done
# Keep the outside resize border. The inherited inner frame was bright white.
sed -i -E 's/^(window\.client\.padding\.(width|height) *:).*/\1 0/' "$theme/themerc"
cat >>"$theme/themerc" <<'THEME'

window.active.button.close.hover.image.color: #ffac99
window.active.button.close.pressed.image.color: #ff806c
window.inactive.button.close.unpressed.image.color: #536878
window.inactive.button.close.hover.image.color: #af3e32
window.inactive.button.close.pressed.image.color: #852c22
THEME
sed -i -e 's@<name>Clearlooks</name>@<name>MeshTor</name>@' -e 's@<number>4</number>@<number>1</number>@' -e '/^<applications>$/a\  <application class="MeshHome"><decor>no</decor><position force="yes"><x>center</x><y>center</y></position></application>' /etc/xdg/openbox/rc.xml
# Let people recover Home or open common tools from any application.
sed -i '/<keybind key="W-e">/,/<\/keybind>/d; /<\/keyboard>/i\
  <keybind key="W-space"><action name="Execute"><command>wmctrl -x -a MeshHome</command></action></keybind>\
  <keybind key="W-e"><action name="Execute"><command>pcmanfm /home/user</command></action></keybind>\
  <keybind key="W-A-s"><action name="Execute"><command>/usr/local/bin/mesh-speech</command></action></keybind>\
  <keybind key="C-A-t"><action name="Execute"><command>/usr/bin/xfce4-terminal --disable-server</command></action></keybind>\
  <keybind key="W-b"><action name="Execute"><command>/usr/local/bin/web --focus-address</command></action></keybind>' /etc/xdg/openbox/rc.xml
# Keep the original window controls and masks across all three palettes.
cp -a /usr/share/themes/MeshTor /usr/share/themes/MeshTorEmber
sed -i -e 's/#475057/#241214/g' -e 's/#EFF0F1/#ece4da/g' \
    -e '/window.inactive.title.bg.color/s/#ece4da/#140a0d/' \
    -e '/window.inactive.border.color/s/#ece4da/#392329/' \
    -e '/window.active.border.color/s/#241214/#ff6a1f/' \
    -e '/window.active.button.\*.hover.image.color/s/#FDFEFF/#ffb35c/' \
    /usr/share/themes/MeshTorEmber/openbox-3/themerc
sed 's@<name>MeshTor</name>@<name>MeshTorEmber</name>@' /etc/xdg/openbox/rc.xml >/usr/local/share/meshtor/ember.xml
sed -e 's/#000000 60/#140a0d 100/g' -e 's/#ffffff 40/#ff6a1f 100/g' \
    -e 's/#aaaaaa 22/#ff6a1f 25/g' -e 's/#777777 20/#391810 75/g' \
    -e 's/^rounded = 4/rounded = 0/' -e 's/^task_font_color = .*/task_font_color = #ece4da 100/' \
    /etc/xdg/tint2/tint2rc >/usr/local/share/meshtor/ember.panel
cp -a /usr/share/themes/MeshTor /usr/share/themes/MeshTorGarrett
sed -i -E '
    /color *:/ {
        s/#[[:xdigit:]]{6}/#ffffff/
        /(\.bg|\.client|\.separator)\.color/ s/#ffffff/#000000/
        /(\.inactive|\.disabled|\.pressed)\..*(text|image)\.color/ s/#ffffff/#aaaaaa/
        /window\.inactive\.border|menu\.separator/ s/#[[:xdigit:]]{6}/#494949/
        /menu\.items\.active\.bg|osd\.hilight\.bg/ s/#000000/#ffffff/
        /menu\.items\.active\.text/ s/#ffffff/#000000/
    }' /usr/share/themes/MeshTorGarrett/openbox-3/themerc
sed 's@<name>MeshTor</name>@<name>MeshTorGarrett</name>@' /etc/xdg/openbox/rc.xml >/usr/local/share/meshtor/garrett.xml
sed -e 's/#000000 60/#000000 100/g;s/#ffffff 40/#ffffff 100/g' \
    -e 's/#aa4400/#494949/g;s/#aa7733/#ffffff/g;s/#cc7700/#666666/g;s/#ffffaa/#444444/g' \
    /etc/xdg/tint2/tint2rc >/usr/local/share/meshtor/garrett.panel
/usr/bin/python3 -I -B /usr/local/lib/meshtor/layout.py
gtk-update-icon-cache -f -t /usr/share/icons/hicolor
fc-cache -f >/dev/null
