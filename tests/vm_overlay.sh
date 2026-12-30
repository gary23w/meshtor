#!/bin/bash
# Source from the PREPARE section of a disposable test build, after
# configure.sh has completed. Never package this test image for distribution.
set -eu
test -n "$src"
test -d root
test -f root/etc/systemd/system/meshtor.service
test ! -e root/etc/systemd/system/meshtor.service.d/qa.conf
install -m755 "$src/tests/vm_probe.py" root/usr/local/lib/meshtor/vm_probe.py
mkdir -p root/etc/systemd/system/meshtor.service.d
cat >root/etc/systemd/system/meshtor.service.d/qa.conf <<'UNIT'
[Service]
WorkingDirectory=/run/meshtor
ExecStart=
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/meshtor/vm_probe.py launch
UNIT
cat >root/etc/systemd/system/mtprobe.service <<'UNIT'
[Unit]
After=meshtor.service
[Service]
User=user
Group=meshdesk
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/meshtor/vm_probe.py observe
StandardOutput=tty
TTYPath=/dev/ttyS0
RestrictAddressFamilies=AF_UNIX
UNIT
ln -s ../mtprobe.service root/etc/systemd/system/multi-user.target.wants/mtprobe.service
