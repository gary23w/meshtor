#!/bin/bash
# This script is executed in the isolated Debian image tree.
set -euo pipefail
test -e /etc/meshtor-image-build
export DEBIAN_FRONTEND=noninteractive
groupadd --system --gid 731 meshdesk
useradd -r -u 731 -g meshdesk -d /run/meshtor/private -s /usr/sbin/nologin meshnet
useradd -r -u 732 -g meshdesk -d /run/mesh-tools/private -s /usr/sbin/nologin meshcli
useradd -m -u 1000 -U -G meshdesk,netdev,audio,video -s /bin/bash guest
passwd -l root
passwd -l guest
for name in serve connect keygen bench host play directory find room;do ln -s meshtor "/usr/local/bin/$name";done
install -d /usr/share/firefox-esr/distribution
install -m 644 /etc/firefox/policies/policies.json /usr/share/firefox-esr/distribution/policies.json
mkdir -p /etc/polkit-1/rules.d
printf '%s\n' 'polkit.addRule(function(a,s){ if(s.user==="guest" && s.active && s.local && ["org.freedesktop.NetworkManager.network-control","org.freedesktop.NetworkManager.enable-disable-wifi","org.freedesktop.NetworkManager.settings.modify.own","org.freedesktop.NetworkManager.settings.modify.system","org.freedesktop.login1.power-off"].indexOf(a.id)!==-1) return polkit.Result.YES; });' > /etc/polkit-1/rules.d/45-live-network.rules
chmod 755 /usr/local/bin/* /usr/local/lib/meshtor/*
systemctl enable nftables NetworkManager meshtor mesh-tools meshtor-test getty@tty1
systemctl set-default graphical.target
systemctl mask systemd-timesyncd.service systemd-resolved.service apt-daily.timer apt-daily-upgrade.timer systemd-networkd.service systemd-networkd.socket systemd-random-seed.service
printf 'nameserver 127.0.0.1\noptions timeout:10 attempts:1\n' >/etc/resolv.conf
printf 'MeshTor Linux   /   Live session\n' > /etc/issue
printf 'MeshTor Linux   /   chat   games   web   dns   proxies   wifi   status\n' > /etc/motd
apt-get clean
: > /etc/machine-id
rm -f /var/lib/dbus/machine-id /var/lib/systemd/random-seed /usr/sbin/policy-rc.d /etc/meshtor-image-build
ln -s /etc/machine-id /var/lib/dbus/machine-id
dpkg-query -W -f='${Package} ${Version}\n' > /usr/local/share/packages.txt
sed -i -e 's@<name>Clearlooks</name>@<name>Breeze-ob</name>@' -e 's@<number>4</number>@<number>1</number>@' -e '/^<applications>$/a\  <application class="MeshHome"><decor>no</decor><position force="yes"><x>center</x><y>center</y></position></application>' /etc/xdg/openbox/rc.xml
