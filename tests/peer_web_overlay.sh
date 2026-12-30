#!/bin/bash
# Source only in a private, temporary staging tree AFTER normal configuration.
# The resulting image contains test keys. Never publish it or install it.
set -eu
test "$1" = --disposable
test -n "$src"
test -f root/etc/systemd/system/meshtor.service
lib=root/usr/local/lib/meshtor
test ! -e "$lib/peer_web_vm.py"
test ! -e "$lib/test-Speed-0"
grep -q '^    hub = Hub(mode)$' "$lib/portal.py"
for prog in peer_web_vm books_vm atlas_vm delta_vm web_vm web_launch; do
    install -m644 "$src/tests/$prog.py" "$lib/$prog.py"
done
for group in Speed Cross Books Slow Meter Form Images Guard Atlas Delta Package; do
    for count in 0 1 2 3; do
        head -c48 /dev/urandom > "$lib/test-$group-$count"
        chmod 644 "$lib/test-$group-$count"
    done
done
sed -i '/^    hub = Hub(mode)$/a\    import peer_web_vm;peer_web_vm.configure(hub)' "$lib/portal.py"
