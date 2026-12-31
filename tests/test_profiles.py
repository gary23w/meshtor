"""Build-only profile tests. No system users, files or services are changed."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tools"))
import accounts
import live_pair


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.units = self.root / accounts.UNITS
        wants = self.units / "multi-user.target.wants"
        wants.mkdir(parents=True)
        for name in ("mesh-pages", "meshtor", "mesh-tools"):
            (wants / f"{name}.service").touch()
        (self.root / "home/user").mkdir(parents=True)
        for file in (accounts.UNITS / "mesh-pages.service", "etc/nftables.conf", "etc/nftables-offline.conf"):
            shutil.copyfile(ROOT / "rootfs" / file, self.root / file)

    def test_portal_follows_linux_login(self):
        accounts.install_profiles(self.root, "2")
        accounts.profile(self.root, "reader", 1001)
        issue = (self.root / "etc/issue").read_text()
        self.assertIn("Private", issue)
        self.assertNotIn("meshtor", issue)
        self.assertNotIn(" / ", issue)
        self.assertEqual((self.root / "home/user").stat().st_mode & 0o777, 0o700)
        self.assertFalse((self.units / "multi-user.target.wants/mesh-pages.service").exists())
        for name, uid in (("user", 1000), ("reader", 1001)):
            service = self.units / f"user@{uid}.service.wants/mesh-pages-{uid}.service"
            data = service.read_text()
            self.assertIn("Wants=meshtor.service mesh-tools.service", data)
            for target in ("meshtor", "mesh-tools"):
                self.assertFalse((self.units / f"multi-user.target.wants/{target}.service").exists())
                self.assertIn("StopWhenUnneeded=yes",
                              (self.units / f"{target}.service.d/session.conf").read_text())
            self.assertIn(f"User={name}\n", data)
            self.assertIn(f"BindsTo=user@{uid}.service\n", data)
            self.assertIn(f"ReadWritePaths=/home/{name}\n", data)
            self.assertIn("NoNewPrivileges=true", data)
            self.assertIn("IPAddressDeny=any", data)
            self.assertIn(f"desktop {{ {uid} }}", data)
            if name != "user":
                self.assertNotIn("/home/user", data)
        for name in ("nftables.conf", "nftables-offline.conf"):
            rules = (self.root / "etc" / name).read_text()
            self.assertLess(rules.index("meta skuid @desktop accept"), rules.index("tcp dport 9173 drop"))
            self.assertLess(rules.index("tcp dport 9173 drop"), rules.index('oifname "lo" accept'))
            self.assertIn("policy drop", rules)

    def test_unit_and_username_boundaries(self):
        for name in ("a\nUser=root", "--help", "a/b", "0x10", "a;b", "a%b", "a"*32):
            self.assertRaises(ValueError, accounts.profile, self.root, name, 1001)
        self.assertRaises(ValueError, accounts.profile, self.root, "root", 0)
        self.assertRaises(ValueError, accounts.profile, self.root, "nobody", 65534)
        with patch.object(accounts, "INSTALLED", self.root / "missing"):
            self.assertRaises(PermissionError, accounts.create)

    def test_live_pair_stages_once_and_removes_copy(self):
        image = self.root / "sample.iso"
        image.write_bytes(b"disposable"*500)
        with live_pair.boot_media(image, stage=True) as local:
            self.assertNotEqual(image, local)
            self.assertEqual(image.read_bytes(), local.read_bytes())
            self.assertFalse(local.stat().st_mode & 0o277)
            for count in (1, 2):
                args = live_pair.command(local, count, single=count == 1)
                self.assertIn("virtio-keyboard-pci", args)
                self.assertIn("virtio-tablet-pci", args)
                # No writable or persistent device. The single desktop's
                # dedicated I/O thread needs an explicit CD attachment.
                self.assertNotIn("-blockdev", args)
                if count == 1:
                    self.assertEqual(args.count("-drive"), 1)
                    self.assertEqual(args[args.index("-drive")+1],
                                     f"media=cdrom,format=raw,if=none,id=live,file={local},readonly=on")
                    self.assertIn("scsi-cd,drive=live,bus=scsi0.0,bootindex=1", args)
                    self.assertNotIn("-cdrom", args)
                else:
                    self.assertNotIn("-drive", args)
                    self.assertEqual(args[args.index("-cdrom")+1], str(local))
        self.assertFalse(local.exists())
        with live_pair.boot_media(image, stage=False) as local:
            self.assertEqual(local, image)
