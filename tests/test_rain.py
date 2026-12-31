"""Headless checks for the same verdict used by the visible rain test."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
import rain


class RainTest(unittest.TestCase):
    def test_200_requires_a_five_millisecond_budget(self):
        result = rain.score([5.0] * 2000, target=200)
        self.assertTrue(result["passed"])
        self.assertEqual(result["fps"], 200)
        self.assertFalse(rain.score([1000 / 120] * 1200, target=200)["passed"])
        self.assertFalse(rain.score([5.0] * 1997 + [15], target=200)["passed"])
        self.assertEqual(rain.score([5.0] * 2000 + [7.5, 7.6], target=200)["late"], 1)
        with self.assertRaises(ValueError):
            rain.score([5.0] * 2000, target=0)

    def test_consistent_frames_and_refresh_rates(self):
        for hz in (120, 144, 165, 240):
            result = rain.score([1000 / hz] * (hz * 10))
            self.assertTrue(result["passed"])
            self.assertAlmostEqual(result["fps"], hz)
            self.assertEqual(result["late"], 0)
        for hz in (30, 55, 60, 75, 100, 110):
            self.assertFalse(rain.score([1000 / hz] * (hz * 10))["passed"])

    def test_minute_needs_the_whole_sample(self):
        with self.assertRaises(ValueError):
            rain.score([1000 / 120] * 7199, 60)
        self.assertTrue(rain.score([1000 / 120] * 7200, 60)["passed"])

    def test_fixed_scene_uses_one_indexed_buffer(self):
        vertices, indices = rain.geometry()
        count = 280 * 24 + 1200
        self.assertEqual(len(vertices), 4 * 10 * count)
        visible = [i for i in range(count) if vertices[i*40 + 8] > 0]
        self.assertLess(len(visible), count)
        self.assertEqual(len(indices), 6 * len(visible))
        self.assertEqual(list(indices[::6]), [4*i for i in visible])
        self.assertEqual(visible[-rain.DROPS:], list(range(count-rain.DROPS, count)))
        self.assertTrue(all(i * rain.GLYPHS in visible for i in range(rain.STREAMS)))
        self.assertEqual(max(indices), 4 * count - 1)
        for channel in (7, 8, 9):
            self.assertGreaterEqual(min(vertices[channel::10]), 0)
            self.assertLessEqual(max(vertices[channel::10]), 1)

    def test_averages_cannot_hide_bad_pacing(self):
        for times in ([5, 11.5] * 610, [8.32] * 1190 + [13] * 13, [8.33] * 1201 + [25]):
            result = rain.score(times)
            self.assertGreater(result["fps"], 114)
            self.assertFalse(result["passed"])
        result = rain.score([16] * 600 + [18] * 30 + [24] * 10)
        self.assertEqual(result["p95"], 18)
        self.assertEqual(result["p99"], 24)

    def test_private_back_buffer_is_cleared_once_and_only_for_its_size(self):
        scene = rain.Scene.__new__(rain.Scene)
        gl = scene.gl = Mock()
        scene.fence = scene.prepared = None
        scene.program = scene.vao = scene.tex = scene.size = scene.seconds = scene.count = 1
        gl.glClientWaitSync.return_value = gl.GL_ALREADY_SIGNALED
        scene.prepare(640, 480)
        gl.glDrawElements.assert_not_called()
        scene.draw(640, 480, 0)
        gl.glClear.assert_called_once()
        self.assertIsNone(scene.prepared)
        scene.prepare(640, 480)
        scene.draw(800, 600, .01)
        self.assertEqual(gl.glClear.call_count, 3)
        gl.glViewport.assert_called_with(0, 0, 800, 600)
        self.assertEqual(gl.glDrawElements.call_count, 2)
        gl.glClientWaitSync.assert_called_once()

    def test_incomplete_runs_cannot_pass(self):
        for times in ([], [16] * 500, [16] * 700 + [0], [math.inf], [math.nan]):
            with self.assertRaises(ValueError):
                rain.score(times)

    def test_no_adapter_identifiers_in_results(self):
        self.assertEqual(rain.renderer_type("virgl (host llvmpipe)"), "Software")
        self.assertEqual(rain.renderer_type("virgl (host device)"), "Virtual GPU")
        self.assertEqual(rain.renderer_type("AMD Radeon example"), "OpenGL")

    def test_scene_and_launchers_are_in_the_image(self):
        self.assertTrue(Path(rain.__file__).with_suffix(".vert").is_file())
        self.assertIn("rain.py", (ROOT / "rootfs/usr/local/bin/rain").read_text())
        packages = (ROOT / "assemble.sh").read_text()
        for name in ("firmware-amd-graphics", "firmware-nvidia-graphics", "firmware-intel-graphics",
                     "libgl1-mesa-dri", "libsdl2-2.0-0", "python3-opengl"):
            self.assertIn(name, packages)
