"""Use an isolated Linux temp directory. No real network or room credentials."""
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import networks

SAMPLE = "A" * 29


class EncryptedMount(unittest.TestCase):
    def test_installer_marker_and_encrypted_root_required(self):
        with patch.object(Path, "is_file", return_value=False):
            self.assertFalse(networks.available())
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "home", return_value=Path("/")):
            with patch.object(Path, "read_text", return_value="CRYPT-LUKS2-example"):
                self.assertTrue(networks.available())
            with patch.object(Path, "read_text", return_value="LVM-example"):
                self.assertFalse(networks.available())
            with patch.object(Path, "read_text", side_effect=PermissionError):
                self.assertFalse(networks.available())


class SavedNetworks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.home())
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.directory = self.home / ".local/share/meshtor"
        self.file = self.directory / networks.FILENAME
        for mock in [patch.object(Path, "home", return_value=self.home),
                     patch.object(networks, "available", return_value=True)]:
            mock.start()
            self.addCleanup(mock.stop)

    def test_refuse_live_or_unencrypted_home(self):
        with patch.object(networks, "available", return_value=False):
            with self.assertRaises(OSError):
                networks.save("Friends", SAMPLE)
            with self.assertRaises(OSError):
                networks.saved()
            self.assertFalse(self.directory.exists())

    def test_explicit_save_reopen_forget(self):
        self.assertEqual(networks.saved(), {})
        self.assertFalse(self.directory.exists())
        networks.save("Friends", "AAAA-" + SAMPLE[4:])
        networks.save("Family", "B" * 29)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(networks.saved(), {"Friends": SAMPLE, "Family": "B" * 29})
        with self.assertRaises(ValueError):
            networks.forget("Friends", "B" * 29)
        networks.forget("Friends", SAMPLE)
        self.assertEqual(networks.saved(), {"Family": "B" * 29})
        networks.forget("Family", "B" * 29)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_bad_input_and_duplicate(self):
        for name in ("", "\n", "   ", "x" * 41):
            with self.assertRaises(ValueError):
                networks.save(name, SAMPLE)
        with self.assertRaises(ValueError):
            networks.save("Friends", "A" * 28 + "\nNEW")
        networks.save("Friends", SAMPLE)
        with self.assertRaises(FileExistsError):
            networks.save("Other", SAMPLE)
        with self.assertRaises(FileExistsError):
            networks.save("Friends", "B" * 29)
        self.assertEqual(networks.saved(), {"Friends": SAMPLE})

    def test_untrusted_file_or_permissions(self):
        networks.save("Friends", SAMPLE)
        self.directory.chmod(0o755)
        with self.assertRaises(OSError):
            networks.saved()
        self.directory.chmod(0o700)
        self.file.chmod(0o644)
        with self.assertRaises(OSError):
            networks.saved()
        self.file.chmod(0o600)
        self.file.write_text('{"Bad":"malformed"}')
        with self.assertRaises(ValueError):
            networks.save("Friends", SAMPLE)
        self.assertEqual(self.file.read_text(), '{"Bad":"malformed"}')

    def test_links_do_not_replace_other_files(self):
        self.directory.mkdir(parents=True, mode=0o700)
        victim = self.home / "other"
        victim.write_text("{}")
        victim.chmod(0o600)
        self.file.symlink_to(victim)
        with self.assertRaises(OSError):
            networks.save("Friends", SAMPLE)
        self.file.unlink()
        os.link(victim, self.file)
        with self.assertRaises(OSError):
            networks.save("Friends", SAMPLE)
        self.assertEqual(victim.read_text(), "{}")
        self.file.unlink()
        self.directory.rmdir()
        self.directory.symlink_to(self.home)
        with self.assertRaises(OSError):
            networks.save("Friends", SAMPLE)


if __name__ == "__main__":
    unittest.main()
