#!/usr/bin/env python3
"""Print a kernel command line for the browser build, taken from the boot menu
of the release ISO, so the build follows the menu of each release.

    python3 -I -B tools/web/boot_flags.py grub.cfg page
    python3 -I -B tools/web/boot_flags.py grub.cfg test

page  the menu's offline entry, as the page boots it
test  the menu's diagnostics entry, as boot_test.mjs boots it
"""
import re
import sys
from pathlib import Path


def entry(menu, flag):
    """The kernel arguments of the one menu entry that carries `flag`."""
    found = []
    for line in menu.splitlines():
        words = line.split()
        if len(words) > 2 and words[0] == "linux" and flag in words[2:]:
            found.append(words[2:])
    if len(found) != 1:
        raise SystemExit(f"Expected one boot menu entry with {flag}, found {len(found)}.")
    return found[0]


def in_the_emulator(args):
    """The entry with the changes every boot in the emulator needs."""
    if "nopersistence" not in args:
        raise SystemExit("This entry no longer has nopersistence. Check how the Storage disk is mounted.")
    # live-boot mounts the Storage disk only with persistence on.
    args = ["persistence" if arg == "nopersistence" else arg for arg in args]
    # With the kernel's ACPI PCI hot-plug driver on, the emulated disk
    # controller disappears from the PCI bus during boot and the system never
    # finds its image.
    args.append("acpiphp.disable=1")
    # The emulated display's driver prefers 1024x768 unless told. Ask for the
    # size the entry names for its console.
    for arg in args:
        size = re.fullmatch(r"video=[^:]+:(\d+)x(\d+).*", arg)
        if size:
            args += [f"bochs.defx={size.group(1)}", f"bochs.defy={size.group(2)}"]
            break
    return " ".join(args)


FLAGS = {"page": "meshtor.offline", "test": "meshtor.test"}


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in FLAGS:
        raise SystemExit("Usage: boot_flags.py GRUB_CFG page|test")
    menu = Path(sys.argv[1]).read_text(encoding="utf-8")
    print(in_the_emulator(entry(menu, FLAGS[sys.argv[2]])))


if __name__ == "__main__":
    main()
