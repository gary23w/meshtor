"""Offline workstation checks. All projects and preferences use a temporary home."""
import ast
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))

import appearance
from hub import Hub
from workbench import PACKS, TEMPLATES, Indicator, create_project, digest, installed_packs


class Workspace(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_projects_never_replace_files(self):
        for kind in TEMPLATES:
            with self.subTest(kind=kind):
                file = create_project(self.root, kind, kind)
                self.assertTrue(file.is_file())
                self.assertEqual(file.parent.stat().st_mode & 0o777, 0o700)
                if file.suffix == ".py":
                    ast.parse(file.read_text())
                file.write_text("user work")
                with self.assertRaises(FileExistsError):
                    create_project(self.root, kind, kind)
                self.assertEqual(file.read_text(), "user work")

    def test_save_precedes_confirmation(self):
        with patch("appearance.path", return_value=self.root / "appearance"):
            appearance.write("Standard")
            with patch("durable.os.fsync", side_effect=OSError("storage error")):
                with self.assertRaises(OSError):
                    appearance.write("0rcus")
                with self.assertRaises(OSError):
                    create_project(self.root, "failed", "c")
            self.assertEqual(appearance.read(), "Standard")
        with patch("durable.os.fsync", wraps=os.fsync) as sync:
            create_project(self.root / "Projects", "first", "python")
            self.assertEqual(sync.call_count, 5)

    def test_paths(self):
        for text in ("", ".", "..", ".secrets", "/tmp", "x/y", "a b", "a\n", "z"*41, "-x", "x;true"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                create_project(self.root, text, "python")
        with self.assertRaises(ValueError):
            create_project(self.root, "first", "untrusted")
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            create_project(alias, "demo", "python")

    def test_own_file_exercise(self):
        program = create_project(self.root, "local", "audit")

        def run():
            return subprocess.check_output([sys.executable, "-I", program], text=True).splitlines()[0]

        self.assertEqual(run(), "Unchanged")
        (program.parent / "sample.txt").write_text("new")
        self.assertEqual(run(), "Changed")

    def test_digest(self):
        target = self.root / "download"
        target.write_bytes(b"hello")
        stop = Event()
        self.assertEqual(digest(target, stop, lambda *_: None), sha256(b"hello").hexdigest())
        self.assertIsNone(digest(target, stop, lambda *_: stop.set()))
        stop.clear()
        with self.assertRaises(ValueError):
            digest(target, stop, lambda *_: target.write_text("x"))
        with self.assertRaises(ValueError):
            digest(self.root, stop, lambda *_: None)
        link = self.root / "link"
        link.symlink_to(target)
        with self.assertRaises(OSError):
            digest(link, stop, lambda *_: None)
        if hasattr(os, "mkfifo"):
            fifo = self.root / "fifo"
            os.mkfifo(fifo)
            with self.assertRaises(ValueError):
                digest(fifo, stop, lambda *_: None)

    def test_signed_packages(self):
        for key, (_, _, names) in PACKS.items():
            for name in names:
                if key == "steam" and name in {"mesa-vulkan-drivers:i386", "libproxychains4:i386",
                                               "libglx-mesa0:i386", "libgl1-mesa-dri:i386"}:
                    continue
                self.assertRegex(name, r"^[a-z0-9][a-z0-9.-]*[a-z0-9]$")
        with patch("workbench.subprocess.run") as command:
            command.return_value.stdout = ("cargo amd64 installed\nrustc amd64 config-files\n"
                                           "shellcheck amd64 installed\nluanti all unpacked\n")
            self.assertEqual(installed_packs(), {"lint"})
            self.assertNotIn("shell", command.call_args.kwargs)
            command.return_value.stdout = "".join(
                f"{pkg.split(':')[0]} amd64 installed\n" for pkg in PACKS["steam"][2])
            self.assertNotIn("steam", installed_packs())
            command.return_value.stdout += "".join(
                f"{pkg.split(':')[0]} i386 installed\n" for pkg in PACKS["steam"][2] if ":" in pkg)
            self.assertIn("steam", installed_packs())
        result = subprocess.run([sys.executable, "-I", "-B", LIB / "workbench.py", "--help"],
                                capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        valid = subprocess.check_output([sys.executable, "-I", "-B", LIB / "workbench.py", "lint"],
                                        text=True)
        self.assertEqual(valid, "shellcheck\n")

    def test_local_access_preferences(self):
        with patch("appearance.path", return_value=self.root / "appearance"):
            self.assertEqual(appearance.access(), (False, False))
            appearance.write("Standard")
            appearance.save_access(True, False)
            self.assertEqual(appearance.access(), (True, False))
            self.assertEqual(appearance.read(), "Standard")
            (self.root / "access").write_text("100")
            self.assertEqual(appearance.access(), (False, False))

    def test_indicator_limits(self):
        for mode in ("offline", "private", "global"):
            hub = Hub(mode, "/nonexistent")
            self.addCleanup(hub.close)
            stats = hub.indicator()
            self.assertEqual(set(stats), {"peers", "private", "local", "web", "connected"})
            self.assertFalse(stats["connected"] or stats["web"])
            self.assertEqual(stats["local"], mode == "offline")
        with patch.object(Indicator, "request", side_effect=TimeoutError()):
            self.assertEqual(Indicator().read(), {})

    def test_shortcuts_and_software_boundary(self):
        config = (ROOT / "configure.sh").read_text()
        for program in ("mesh-home --toggle", "agent-garrett", "mesh-speech", "xfce4-terminal"):
            self.assertIn(program, config)
        apps = (LIB.parents[1] / "bin/apps").read_text()
        self.assertIn("sudo --", apps)
        self.assertNotIn("su --login root", apps)
        self.assertNotIn("meshtor.owner", apps)
        self.assertIn("workbench.py", apps)
        self.assertNotIn("allow-unauthenticated", apps)
        self.assertNotIn("apt install -y", apps)
        installer = (LIB / "install-pack").read_text()
        self.assertIn("EUID == 0", installer)
        self.assertIn("update --error-on=any", installer)
        self.assertIn("--no-remove --simulate install", installer)
        self.assertIn('admin /usr/local/lib/meshtor/install-pack "$2"', apps)
        for path in ("desktop.py", "web.py", "orbit.py"):
            ast.parse((LIB / path).read_text())


if __name__ == "__main__":
    unittest.main()
