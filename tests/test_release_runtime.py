"""The publisher must reject older desktop assets inside a newer ISO."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_runtime as checks


class ImageFiles(unittest.TestCase):
    def test_release_detects_mixed_desktop_versions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            library = "usr/local/lib/meshtor/browser/sites.json"
            mail = "usr/local/lib/meshtor/mail_app.py"
            logout = "button_lclick_command = /usr/local/bin/mesh-home --logout\n"

            def panel(variant, first_apps):
                order = ("home", *first_apps, "pcmanfm", "xfce4-terminal", "geany")
                return logout + "".join(
                    f"launcher_item_app = /usr/local/share/meshtor/{variant}-{app}.desktop\n" for app in order)

            for name in (*checks.REQUIRED, *checks.PANELS, library, mail, checks.LAYOUT):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if name in checks.PANELS:
                    path.write_text(panel(checks.PANELS[name], ("meshtor-web", "meshtor-mail", "agent-garrett")))
                elif name in (mail, checks.LAYOUT):
                    shutil.copyfile(checks.REPO / "rootfs" / name, path)
                else:
                    path.write_text("current")
            expected = {name: hashlib.sha256((root / name).read_bytes()).digest()
                        for name in (library, mail, checks.LAYOUT)}
            checks.check_tree(root, expected)
            for name in (*expected, *checks.PANELS, *checks.REQUIRED):
                path = root / name
                original = path.read_bytes()
                path.unlink()
                with self.subTest(name=name), self.assertRaises((ValueError, FileNotFoundError)):
                    checks.check_tree(root, expected)
                path.write_bytes(original)
            for name in (library, mail):
                path = root / name
                original = path.read_bytes()
                path.write_text("old")
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "stale runtime"):
                    checks.check_tree(root, expected)
                path.write_bytes(original)
            for name, variant in checks.PANELS.items():
                path = root / name
                original = path.read_bytes()
                path.write_text(panel(variant, ("agent-garrett", "meshtor-web", "meshtor-mail")))
                with self.subTest(panel=name), self.assertRaisesRegex(ValueError, "Stale taskbar"):
                    checks.check_tree(root, expected)
                path.write_bytes(original)
            (root / "usr/local/share/meshtor/ember.panel").write_text(logout * 2)
            with self.assertRaisesRegex(ValueError, "one logout"):
                checks.check_tree(root, expected)

    def test_legacy_release_reads_its_own_order(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "layout.py"
            path.write_text('PINS = ("meshtor-home", "agent-garrett", "meshtor-web", "meshtor-mail")')
            self.assertEqual(checks.launcher_order(path), ("home", "agent-garrett", "meshtor-web", "meshtor-mail"))
