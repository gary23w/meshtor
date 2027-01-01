"""Check the offline game launcher without starting an OpenGL session."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import blocks


class BlocksTests(unittest.TestCase):
    def test_first_run_creates_a_playable_local_world(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            cmd = blocks.command(home, False, 4)
            self.assertEqual(cmd[0], "/usr/games/luanti")
            self.assertIn("--go", cmd)
            self.assertEqual(cmd[cmd.index("--gameid") + 1], "minetest")
            self.assertNotIn("--address", cmd)
            self.assertNotIn("--server", cmd)
            world = Path(cmd[cmd.index("--world") + 1])
            self.assertTrue(world.is_relative_to(home))
            settings = (world / "world.mt").read_text().splitlines()
            self.assertIn("gameid = minetest", settings)
            self.assertIn("backend = sqlite3", settings)
            self.assertIn("creative_mode = true", settings)
            config = Path(cmd[cmd.index("--config") + 1]).read_text().splitlines()
            self.assertIn("bind_address = 127.0.0.1", config)
            self.assertIn("server_announce = false", config)
            self.assertIn("enable_client_modding = false", config)

    def test_reopening_preserves_settings_and_world(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            cmd = blocks.command(home, True, 1)
            config = Path(cmd[cmd.index("--config") + 1])
            world = Path(cmd[cmd.index("--world") + 1]) / "world.mt"
            config.write_text("viewing_range = 80\n")
            world.write_text("gameid = minetest\ncreative_mode = false\n")
            self.assertEqual(blocks.command(home, False, 16), cmd)
            self.assertEqual(config.read_text(), "viewing_range = 80\n")
            self.assertIn("creative_mode = false", world.read_text())

    def test_soft_renderer_and_worker_budget(self):
        soft = blocks.defaults(True, 1)
        fast = blocks.defaults(False, 32)
        self.assertEqual(soft["mesh_generation_threads"], 1)
        self.assertEqual(fast["mesh_generation_threads"], 2)
        self.assertEqual(soft["enable_dynamic_shadows"], "false")
        self.assertLess(soft["viewing_range"], fast["viewing_range"])
        self.assertEqual(fast["fps_max"], 120)
        self.assertLess(fast["fps_max_unfocused"], fast["fps_max"])

    def test_included_in_build_and_both_menus(self):
        package_list = (ROOT / "assemble.sh").read_text()
        self.assertIn("luanti luanti-game-minetest", package_list)
        self.assertIn("--gameid list", package_list)
        for path in ("desktop.py", "games.py"):
            self.assertIn("/usr/local/lib/meshtor/blocks.py", (LIB / path).read_text())
