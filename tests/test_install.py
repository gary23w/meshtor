"""Offline safety checks. These tests never issue a disk or mount command."""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import install


def disk():
    return dict(path="/dev/vda", type="disk", size=20 * install.GIB, ro=False, model="Sample",
                serial="Test", tran="virtio", diskseq="7", mountpoints=[None], **{"maj:min": "8:0"},
                children=[dict(path="/dev/vda1", type="part", ro=False, mountpoints=[None],
                               **{"maj:min": "8:1"})])


class DiskTests(unittest.TestCase):
    def test_exclude_source_even_when_its_partition_is_unmounted(self):
        self.assertFalse(install.eligible(disk(), "8:0"))
        self.assertFalse(install.eligible(disk(), "8:1"))
        self.assertTrue(install.eligible(disk(), "11:0"))

    def test_exclude_busy_or_read_only(self):
        for change in [dict(mountpoints=["/mnt"]), dict(mountpoints=["[SWAP]"]),
                       dict(ro=True), dict(type="lvm"), dict(children=[dict(type="crypt")])]:
            d = disk()
            d["children"][0].update(change)
            self.assertFalse(install.eligible(d, "11:0"))
        for change in [dict(size=install.MIN_DISK - 1), dict(ro=True), dict(type="loop"),
                       dict(path="/dev/loop0"), dict(path="/dev/vda1"), dict(mountpoints=["/"])]:
            self.assertFalse(install.eligible(disk() | change, "11:0"))

    def test_partition_names(self):
        for dev, expected in [("sda", "sda4"), ("vda", "vda4"), ("nvme1n2", "nvme1n2p4"),
                              ("mmcblk0", "mmcblk0p4")]:
            self.assertEqual(install.partition("/dev/" + dev, 4), "/dev/" + expected)

    def test_no_commands_if_target_changed(self):
        for update in [dict(diskseq="8"), dict(serial="Other"), dict(size=1), dict(source="8:3")]:
            selected = disk()
            with patch.object(install, "inventory", return_value={"/dev/vda": selected | update}), \
                    patch.object(install, "run") as run:
                with self.assertRaises(install.InstallError):
                    install.make_partitions(selected)
                run.assert_not_called()

    def test_no_console_access_without_dedicated_boot(self):
        with patch.object(Path, "read_text", return_value="boot=live"), \
                patch.object(install, "wizard") as wizard, patch.object(install, "run") as run:
            with self.assertRaises(SystemExit):
                install.main()
            wizard.assert_not_called()
            run.assert_not_called()

    def simulate(self, inputs, passwords, result):
        selected = disk()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), \
                patch.object(install, "inventory", return_value={"/dev/vda": selected}), \
                patch.object(install, "run") as run, patch.object(install, "install") as start, \
                patch.object(install.signal, "signal"), patch("builtins.input", side_effect=inputs), \
                patch.object(install.getpass, "getpass", side_effect=passwords):
            if isinstance(result, type):
                with self.assertRaises(result):
                    install.wizard()
                start.assert_not_called()
            else:
                install.wizard()
                start.assert_called_once()
                target, key, login, private = start.call_args.args
                self.assertEqual(selected, target)
                self.assertEqual(private, result)
                self.assertFalse(any(key) or any(login))
            run.assert_not_called()
            for p in passwords:
                if p:
                    self.assertNotIn(p, output.getvalue())

    def test_require_exact_confirmation_and_distinct_secrets(self):
        secrets = ["testing disk entry"] * 2 + ["testing login entry"] * 2
        for target in ["", "/dev/sda", "/dev/vda1"]:
            self.simulate([target], [], install.Cancelled)
        for phrase in ["", "yes", "erase /dev/sda", "erase /dev/vda "]:
            self.simulate(["/dev/vda", "1", phrase], secrets, install.Cancelled)
        self.simulate(["/dev/vda", "2"], secrets[:2] * 2, install.InstallError)
        self.simulate(["/dev/vda", "2"], ["abc", "not the same text", "mismatch", ""],
                      install.Cancelled)
        for option in ("1", "2", "3"):
            self.simulate(["/dev/vda", option, "erase /dev/vda"], secrets, option)

    def test_no_password_in_arguments_or_failure_text(self):
        data = bytearray(b"dummy test input")
        response = install.subprocess.CompletedProcess(["mock"], 1, stderr=b"dummy test input")
        with patch.object(install.subprocess, "run", return_value=response) as process:
            with self.assertRaises(install.InstallError) as err:
                install.run("mock", "--key-file", "-", secret=data)
        self.assertNotIn("dummy", str(err.exception))
        self.assertEqual(process.call_args.args[0], ("mock", "--key-file", "-"))
        self.assertIs(process.call_args.kwargs["input"], data)

    def test_live_default_cannot_launch_installer(self):
        cfg = (Path(__file__).resolve().parents[1] / "grub.cfg").read_text()
        global_config, *entries = cfg.split("menuentry ")
        self.assertIn("set default=0", global_config)
        self.assertIn("nopersistence", entries[0])
        self.assertIn("meshtor.install", entries[1])
        self.assertIn("systemd.unit=meshtor-install.service", entries[1])
        for entry in [entries[0], *entries[2:]]:
            self.assertNotIn("meshtor.install", entry)
        for entry in entries:
            self.assertIn("noswap", entry)
            self.assertIn("systemd.gpt_auto=0", entry)


if __name__ == "__main__":
    unittest.main()
