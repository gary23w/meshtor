"""The publisher must reject older desktop assets inside a newer ISO."""
import hashlib
from pathlib import Path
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
            logout = "button_lclick_command = /usr/local/bin/mesh-home --logout\n"
            for name in (*checks.REQUIRED, *checks.PANELS, library):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(logout if name in checks.PANELS else "current")
            expected = {library: hashlib.sha256(b"current").digest()}
            checks.check_tree(root, expected)
            for name in (library, *checks.PANELS, *checks.REQUIRED):
                path = root / name
                original = path.read_bytes()
                path.unlink()
                with self.subTest(name=name), self.assertRaises((ValueError, FileNotFoundError)):
                    checks.check_tree(root, expected)
                path.write_bytes(original)
            (root / library).write_text("old")
            with self.assertRaisesRegex(ValueError, "stale runtime"):
                checks.check_tree(root, expected)
            (root / library).write_bytes(b"current")
            (root / checks.PANELS[1]).write_text(logout * 2)
            with self.assertRaisesRegex(ValueError, "one logout"):
                checks.check_tree(root, expected)
