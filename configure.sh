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
# WebKit imports successfully even when the image cannot decode MP4. Check
# actual factories with a fresh registry so stale metadata cannot hide missing
# plugins. The temporary registry is specific to the build machine.
python3 -IB - <<'PY'
import ctypes as c
import os
import tempfile
with tempfile.TemporaryDirectory() as folder:
    os.environ["GST_REGISTRY_1_0"] = os.path.join(folder, "registry.bin")
    gst = c.CDLL("libgstreamer-1.0.so.0")
    gst.gst_init(None, None)
    gst.gst_element_factory_make.argtypes = (c.c_char_p, c.c_char_p)
    gst.gst_element_factory_make.restype = c.c_void_p
    gst.gst_object_unref.argtypes = (c.c_void_p,)
    for factory in ("qtdemux", "avdec_h264", "avdec_aac", "matroskademux", "vp8dec", "opusdec"):
        element = gst.gst_element_factory_make(factory.encode(), None)
        if not element:
            raise SystemExit("Web is missing a GStreamer element " + factory)
        gst.gst_object_unref(element)
PY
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
done
/usr/bin/python3 -I -B /usr/local/lib/meshtor/identity.py
ln -s /usr/share/icons/hicolor/128x128/apps/meshtor.png /usr/share/pixmaps/meshtor.png
install -d -m 700 -o user -g user /home/user/Downloads /home/user/Documents
systemctl enable nftables NetworkManager meshtor mesh-tools mesh-pages meshtor-test meshtor-owner getty@tty1
systemctl set-default graphical.target
systemctl mask systemd-timesyncd.service systemd-resolved.service apt-daily.timer apt-daily-upgrade.timer systemd-networkd.service systemd-networkd.socket systemd-random-seed.service
printf 'nameserver 127.0.0.1\noptions timeout:10 attempts:1\n' >/etc/resolv.conf
cat >/etc/issue <<'BANNER'

   MeshTor OS    Live session

        Username    user
        Password    meshtor

   The password is public. Changes disappear at shutdown.
   Use Owner session at boot for temporary root access.

BANNER
printf 'MeshTor OS - chat   friends   share   games   apps   tools   web   mail   dns   proxies   wifi   status\n' > /etc/motd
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
    for state in "" _hover _pressed; do
        install -m644 "/usr/local/share/meshtor/$glyph.xbm" "$theme/$glyph$state.xbm"
    done
done
sed -i -e 's@<name>Clearlooks</name>@<name>MeshTor</name>@' -e 's@<number>4</number>@<number>1</number>@' -e '/^<applications>$/a\  <application class="MeshHome"><decor>no</decor><position force="yes"><x>center</x><y>center</y></position></application>' /etc/xdg/openbox/rc.xml
# Let people recover Home or open common tools from any application.
sed -i '/<keybind key="W-e">/,/<\/keybind>/d; /<\/keyboard>/i\
  <keybind key="W-space"><action name="Execute"><command>wmctrl -x -a MeshHome</command></action></keybind>\
  <keybind key="W-e"><action name="Execute"><command>pcmanfm /home/user</command></action></keybind>\
  <keybind key="W-A-s"><action name="Execute"><command>/usr/local/bin/mesh-speech</command></action></keybind>\
  <keybind key="C-A-t"><action name="Execute"><command>/usr/bin/xfce4-terminal --disable-server</command></action></keybind>\
  <keybind key="W-b"><action name="Execute"><command>/usr/local/bin/web --focus-address</command></action></keybind>' /etc/xdg/openbox/rc.xml
# layout.py writes the colours, font settings and panel profiles for all three.
cp -a /usr/share/themes/MeshTor /usr/share/themes/MeshTorEmber
cp -a /usr/share/themes/MeshTor /usr/share/themes/MeshTorGarrett
/usr/bin/python3 -I -B /usr/local/lib/meshtor/layout.py
gtk-update-icon-cache -f -t /usr/share/icons/hicolor
fc-cache -f >/dev/null
