"""Compile the native weather step in a temporary directory on the Linux test host."""
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import storm_scene as storm


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("cc"),
                     "Linux C compiler required")
class StormField(unittest.TestCase):
    def test_physics_is_reproducible_and_uses_the_full_field(self):
        with tempfile.TemporaryDirectory() as temp:
            # The live OS uses TinyCC. Test the shipped, hardened library there.
            if os.environ.get("MESHTOR_TEST_INSTALLED") == "1":
                installed = Path("/usr/local/lib/meshtor")
                self.assertEqual((installed / "storm.c").read_bytes(), (LIB / "storm.c").read_bytes())
                so = installed / "storm.so"
            else:
                so = Path(temp) / "storm.so"
                subprocess.run(["cc", "-O2", "-fPIC", "-shared", "-Wl,-z,noexecstack",
                                "-o", str(so), str(LIB / "storm.c"), "-lm"],
                               check=True)
            wind = storm.Wind(so)
            self.assertTrue(all(wind.field[i] for i in range(0, storm.CELLS, 1024)))
            wind.step(3.125)
            initial = bytes(wind.drops)
            self.assertEqual(len(initial), storm.STREAM_BYTES)
            self.assertTrue(all(map(math.isfinite, wind.drops)))
            self.assertTrue(all(.99 < z < 66.54 for z in wind.drops[2::8]))
            wind.step(3.15)
            self.assertNotEqual(initial, bytes(wind.drops))
            wind.step(3.125)
            self.assertEqual(initial, bytes(wind.drops))
            self.assertFalse(wind.sample(wind.field, storm.CELLS - 1, wind.drops, storm.PARTICLES, 0))
            self.assertFalse(wind.sample(wind.field, storm.CELLS, wind.drops, storm.PARTICLES - 1, 0))
            with self.assertRaises(RuntimeError):
                wind.step(float("nan"))
