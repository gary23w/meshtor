"""Offline capability detection and display selection."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tools"))
import rendering
import live_pair


class Rendering(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("rendering.os.access", return_value=True)
    @patch("rendering.subprocess.run")
    def test_direct_rendering_alone_is_not_hardware(self, run, access):
        info = b"direct rendering: Yes\n   Accelerated: yes\n"
        for output, ok in ((info, True), (info + b"llvmpipe", False),
                           (info.replace(b"yes", b"no"), False),
                           (info.replace(b"Yes", b"No"), False), (b"", False)):
            run.return_value = subprocess.CompletedProcess([], 0, stdout=output)
            self.assertEqual(rendering.detect(), ok)
        run.side_effect = subprocess.TimeoutExpired("glxinfo", 2)
        self.assertFalse(rendering.detect())
        run.reset_mock()
        access.return_value = False
        self.assertFalse(rendering.detect())
        run.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    def test_fallback_is_available_per_launch(self):
        self.assertFalse(rendering.accelerated())
        os.environ["MESHTOR_ACCELERATED"] = "1"
        self.assertTrue(rendering.accelerated())
        for variable in ("MESHTOR_SOFTWARE_RENDERING", "WEBKIT_DISABLE_DMABUF_RENDERER"):
            with patch.dict(os.environ, {variable: "1"}):
                self.assertFalse(rendering.accelerated())

    def test_graphics_pair_and_default(self):
        for hardware in (False, True):
            cmd = live_pair.command("sample.iso", 1, True, virgl=hardware)
            self.assertEqual("virtio-vga-gl" in cmd, hardware)
            self.assertEqual(cmd[cmd.index("-vga")+1], "none" if hardware else "virtio")
            self.assertIn("gl=on" if hardware else "gl=off", cmd[cmd.index("-display")+1])
        self.assertNotIn("virtio-vga-gl", live_pair.command("sample.iso", 2))
