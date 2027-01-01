"""Compile and check the native weather step in a temporary directory."""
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


class StormDepth(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc") or shutil.which("gcc"), "C compiler required")
    def test_every_phase_matches_the_scalar_wrap(self):
        # Use the same C float rounding and math library for both paths.
        source = """
#include "storm.c"
static uint32_t field[CELLS];
static float drops[DROPS*8];
int main(void) {
    const float times[] = {0.f, .0000001f, .25f, 3.125f, 60.f, 1800.f, 3599.99975f};
    for (unsigned base = 0; base < 65536; base += DROPS) {
        for (unsigned i = 0; i < DROPS; ++i) field[i] = (base+i) & 65535u;
        for (unsigned j = 0; j < sizeof(times)/sizeof(*times); ++j) {
            float t = times[j], distance = 54.f*t + 44.f*sinf(t*.23f);
            if (storm_sample(field, CELLS, drops, DROPS, t) != DROPS) return 1;
            for (unsigned i = 0; i < DROPS; ++i) {
                float z = field[i]*.001f - distance;
                if (drops[i*8+2] != 1.f + z - floorf(z/65.536f)*65.536f) return 2;
            }
        }
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / ("depth.exe" if sys.platform == "win32" else "depth")
            subprocess.run([shutil.which("cc") or shutil.which("gcc"), "-O2", "-std=c11",
                            "-I", str(LIB), "-x", "c", "-", "-o", str(exe), "-lm"],
                           check=True, text=True, input=source)
            subprocess.run([str(exe)], check=True)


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
            # All four bytes of the seeds are needed. Higher cells store
            # the next layer's wind in their otherwise unused byte.
            seed = 747796405
            for i in range(storm.PARTICLES):
                seed ^= (seed << 13) & 0xffffffff
                seed ^= seed >> 17
                seed ^= (seed << 5) & 0xffffffff
                self.assertEqual(wind.field[i], seed)
            for index in (storm.PARTICLES, 65535, 65536, storm.CELLS-65536, storm.CELLS-1):
                self.assertEqual((wind.field[index] >> 16) & 255,
                                 wind.field[(index+65536) % storm.CELLS] & 255)
            # Cover the wrapped and unwrapped positions for all eight speeds.
            wind.step(.25)
            squall = 1.1 + 1.35*math.sin(.25*.55)
            for i in range(storm.PARTICLES):
                seed = wind.field[i]
                y = ((seed >> 24)*.18 - .25*(19+(i & 7))) % 46.08 - 23.04
                x = (((seed >> 16) & 255)-127.5)*.36
                gust = (wind.drops[i*8+4]-.25*squall)/.0009
                self.assertAlmostEqual(wind.drops[i*8+1], y, delta=.00002)
                self.assertAlmostEqual(wind.drops[i*8], x+squall*y*.15+.002*gust, delta=.00003)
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
