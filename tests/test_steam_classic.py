"""Only use made-up headers, package names and a stand-in game process."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import steam_classic as classic


class SteamClassic(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base = self.home / ".steam/root/steamapps/common/Ultimate Doom/base"
        (self.base / "doom2").mkdir(parents=True)
        self.one = self.base / "DOOM.WAD"
        self.two = self.base / "doom2/DOOM2.WAD"
        self.engine = self.home / ".steam/meshtor-crispy"
        self.enterContext(patch.object(classic, "ENGINE", self.home / "absent"))
        self.enterContext(patch.object(classic.Indicator, "gate", return_value={"web": True}))
        self.run = self.enterContext(patch.object(classic.subprocess, "run"))
        self.run.return_value.returncode = 0
        self.data = struct.pack("<4sII", b"IWAD", 1, 12) + bytes(16)

    def test_only_complete_original_files(self):
        self.assertIsNone(classic.game_file(self.home, "1"))
        for wrong in (b"", self.data[:-1], self.data.replace(b"IWAD", b"PWAD")):
            self.one.write_bytes(wrong)
            self.assertIsNone(classic.game_file(self.home, "1"))
        self.two.write_bytes(self.data)
        self.assertEqual(classic.game_file(self.home, "2"), self.two)
        with self.assertRaises(RuntimeError):
            classic.play(self.home, "1")
        self.run.assert_not_called()

    @unittest.skipUnless(sys.platform == "linux", "Linux links")
    def test_linked_data_and_engine_refused(self):
        self.two.write_bytes(self.data)
        self.one.symlink_to(self.two)
        self.assertIsNone(classic.game_file(self.home, "1"))
        self.engine.symlink_to(self.base)
        with self.assertRaises(RuntimeError):
            classic.play(self.home, "2")
        self.assertEqual(self.run.call_count, 1)

    def test_firewall_and_consent_before_download(self):
        self.one.write_bytes(self.data)
        self.run.return_value.returncode = 1
        with self.assertRaisesRegex(RuntimeError, "firewall"):
            classic.play(self.home, "1")
        self.run.return_value.returncode = 0
        with patch("builtins.input", return_value=""):
            self.assertEqual(classic.play(self.home, "1"), 0)
        self.assertFalse(self.engine.exists())
        for record in self.run.call_args_list:
            self.assertEqual(record.args[0], ["/usr/bin/systemctl", "is-active", "--quiet", "nftables.service"])

    def test_no_download_without_web(self):
        for status in (None, {"web": False}):
            with patch.object(classic.Indicator, "gate", return_value=status):
                with self.assertRaisesRegex(RuntimeError, "Tor"):
                    classic.install(self.engine)
        self.run.assert_not_called()

    def test_incomplete_install_does_not_publish_engine(self):
        with self.assertRaisesRegex(RuntimeError, "missing"):
            classic.install(self.engine)
        self.assertFalse(self.engine.exists())
        self.assertEqual(list(self.engine.parent.iterdir()), [self.home / ".steam/root"])

    def test_system_engine_uses_fixed_arguments_offline(self):
        self.one.write_bytes(self.data)
        self.two.write_bytes(self.data)
        with patch.object(classic, "ENGINE", Path(sys.executable)), \
                patch.object(classic.Indicator, "gate", return_value=None):
            for number, wad, warp in (("1", self.one, ["1", "1"]), ("2", self.two, ["1"])):
                self.assertEqual(classic.play(self.home, number), 0)
                argv = self.run.call_args.args[0]
                self.assertEqual(argv, [sys.executable, "-noautoload", "-iwad", str(wad),
                                        "-geometry", "800x600", "-warp", *warp])
                self.assertNotIn("shell", self.run.call_args.kwargs)
                self.assertEqual(self.run.call_args.kwargs["env"]["SDL_RENDER_DRIVER"], "software")
        self.assertEqual(self.run.call_count, 4)

    @unittest.skipUnless(sys.platform == "linux", "Linux executable and ownership checks")
    def test_unprivileged_download_and_reuse(self):
        self.one.write_bytes(self.data)
        def stub(argv, **kw):
            if argv[0] == "/usr/bin/apt-get":
                self.assertIn("APT::Get::AllowUnauthenticated=false", argv)
                self.assertIn("Acquire::https::Proxy=socks5h://127.0.0.1:9150/", argv)
                self.assertEqual(argv[argv.index("download") + 1:], list(classic.PACKAGES))
                self.assertEqual(len(classic.PACKAGES), 9)
                self.assertEqual(set(kw["env"]), {"PATH", "LC_ALL"})
                for name in classic.PACKAGES:
                    (kw["cwd"] / (name + "_1.deb")).touch()
            elif argv[0] == "/usr/bin/dpkg-deb":
                self.assertEqual(argv[1], "-x")
                binary = Path(argv[3]) / "usr/games/crispy-doom"
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch(mode=0o700)
            else:
                self.assertIn(argv[0], ("/usr/bin/systemctl", str(self.engine / "usr/games/crispy-doom")))
            return subprocess.CompletedProcess(argv, 0)

        self.run.side_effect = stub
        with patch("builtins.input", return_value="y"):
            self.assertEqual(classic.play(self.home, "1"), 0)
        self.assertEqual(self.run.call_count, 13)
        self.assertEqual(self.run.call_args_list[-2].args[0][0], "/usr/bin/systemctl")
        self.assertTrue(self.engine.is_dir())
        with patch.object(classic.Indicator, "gate", return_value=None):
            self.assertEqual(classic.play(self.home, "1"), 0)
        self.assertEqual(self.run.call_count, 15)


@unittest.skipUnless(os.environ.get("MESHTOR_TEST_DISPLAY") and
                     os.environ.get("MESHTOR_TEST_DISPLAY") == os.environ.get("DISPLAY"),
                     "Use an isolated desktop display")
class GamesMenu(unittest.TestCase):
    def test_only_installed_levels_have_buttons(self):
        import runpy
        import tkinter as tk
        import appearance
        import desk

        def buttons(parent):
            for child in parent.winfo_children():
                if isinstance(child, tk.Button):
                    yield child
                yield from buttons(child)

        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch.object(desk, "use_print"))
        self.enterContext(patch.object(appearance.Theme, "app_icon", return_value=str(LIB / "browser/mark.png")))
        self.enterContext(patch.object(tk.Tk, "mainloop"))
        term = self.enterContext(patch.object(desk, "term"))
        folder = home / ".steam/root/steamapps/common/Ultimate Doom/base"
        (folder / "doom2").mkdir(parents=True)
        for count, name in enumerate((None, "DOOM.WAD", "doom2/DOOM2.WAD")):
            if name:
                (folder / name).write_bytes(struct.pack("<4sII", b"IWAD", 1, 12) + bytes(16))
            root = runpy.run_path(str(LIB / "games.py"))["root"]
            try:
                root.update_idletasks()
                matches = [b for b in buttons(root) if b.cget("text") in ("DOOM", "DOOM II")]
                self.assertEqual(len(matches), count)
                for i, button in enumerate(matches):
                    button.invoke()
                    term.assert_called_with("/usr/local/bin/mesh-doom", str(i + 1))
            finally:
                root.destroy()


if __name__ == "__main__":
    unittest.main()
