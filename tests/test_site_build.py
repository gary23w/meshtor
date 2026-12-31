"""Build integration and verified provider scheduling. No Tor or external IO."""
import base64
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "rootfs/usr/local/lib/meshtor"), str(ROOT / "tools")]
from bulletins import Board
from test_bulletins import Channel, PNG, publish
from site_images import build, write_outputs
import webassets

ORIGIN = "https://example.org"


class SiteBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cover = self.folder / "logo.png"
        self.cover.write_bytes(base64.b64decode(PNG))
        self.colors = self.folder / "colors.css"
        self.colors.write_text(".mt-name{color:#108010}", encoding="ascii")
        self.paths = [self.cover, self.colors]

    def test_outputs_round_trip_and_detect_change(self):
        artifacts = build(ORIGIN, self.paths, "/public/img/")
        self.assertEqual(artifacts, build(ORIGIN+"/", self.paths, "/public/img/"))
        self.assertIn('url("/public/img/logo.png")', artifacts["meshtor.css"])
        self.assertNotIn(str(self.folder), str(artifacts))
        pack = json.loads(artifacts["site.mtpack"])
        self.assertEqual(pack["format"], "meshtor-site-1")
        self.assertTrue(artifacts["meshtor.headers"].startswith("MeshTor-Assets: v2="))
        self.assertEqual(artifacts["meshtor.headers"].strip(), "MeshTor-Assets: " + pack["token"])
        data = dict(action="global-publish", title="Cover", public=True, updates=True,
                    origin=pack["origin"], files=pack["files"], expectedToken=pack["token"])
        board = Board()
        board.change_public(data)
        self.assertEqual(board.image_token, data["expectedToken"])
        self.assertEqual(board.item[0]["assets"]["revision"], 1)
        record = board.change_public(dict(action="global-images", id=board.key))
        self.assertEqual(webassets.prepare(record)[2], pack["token"])
        for changed in (dict(public=False), dict(origin="https://other.example.org"),
                        dict(files=list(reversed(pack["files"]))), dict(expectedToken="wrong")):
            with self.assertRaises(ValueError):
                Board().change_public(dict(data, **changed))
        directory = self.folder / "build"
        write_outputs(directory, artifacts, False)
        marker = directory / "existing"
        marker.write_bytes(b"kept")
        write_outputs(directory, artifacts, True)
        self.colors.write_text(".mt-name{color:#123456}", encoding="ascii")
        new = build(ORIGIN, self.paths, "/public/img/")
        with self.assertRaisesRegex(ValueError, "stale"):
            write_outputs(directory, new, True)
        self.assertEqual((directory / "site.mtpack").read_text(), artifacts["site.mtpack"])
        write_outputs(directory, new, False)
        write_outputs(directory, new, True)
        self.assertEqual(marker.read_bytes(), b"kept")

    def test_preserve_inputs_on_output_collision(self):
        source = self.folder / "meshtor.css"
        contents = self.colors.read_bytes()
        source.write_bytes(contents)
        inputs = [source, self.cover]
        with self.assertRaisesRegex(ValueError, "separate"):
            write_outputs(self.folder, build(ORIGIN, inputs), False, inputs)
        self.assertEqual(source.read_bytes(), contents)
        self.assertFalse((self.folder / "site.mtpack").exists())

    def test_legacy_header_path_safety_and_limits(self):
        self.assertIn("MeshTor-Images: v1=", build(ORIGIN, [self.cover])["meshtor.headers"])
        for path in ["//other.org/", "/../", "relative/", "/bad path/", '/f")}/', "/a?b/"]:
            with self.assertRaises(ValueError):
                build(ORIGIN, self.paths, path)
        for files in [[], self.paths*5, [self.cover, self.cover]]:
            with self.assertRaises(ValueError):
                build(ORIGIN, files)
        self.colors.write_text(".mt-name{color:url(//elsewhere)}", encoding="ascii")
        with self.assertRaises(ValueError):
            build(ORIGIN, self.paths)


class ProviderChoice(unittest.TestCase):
    def setUp(self):
        self.now = time.monotonic()
        self.board = Board()
        publish(self.board)
        self.board.sharing = False
        self.board.window = 8
        self.board.quota = 48
        self.board.offers = {p: self.now+30 for p in ["a", "b", "c"]}

    def test_fastest_proven_provider_gets_tail_and_quota_has_priority(self):
        b, now = self.board, self.now
        b.speeds = {"a": .20, "b": .78, "c": .29}
        b.response = {p:(t, now) for p, t in b.speeds.items()}
        self.assertEqual(b.schedule(["a","b","c"], [5,6], now), ["a","c"])
        b.pending[7] = ("a", "request", now)
        self.assertEqual(b.schedule(["a","b","c"], [5,6], now), ["c","a"])
        self.assertEqual(b.allowance("b", now, 4), 1)
        b.pending[8] = ("b", "request", now)
        self.assertEqual(b.allowance("b", now, 4), 0)
        b.spent["a"] = b.spent["c"] = (now, 44)
        self.assertEqual(b.schedule(["a","b","c"], [5], now), ["b"])
        self.assertEqual(b.allowance("b", now, 4), 4)

    def test_history_only_from_valid_pieces_and_forgotten(self):
        b, now = self.board, self.now
        raw = b.blocks[0]
        b.discard()
        b.pending[0] = ("bad", "tag", now)
        b.piece("bad", "tag", 0, "AAAA", now+.1)
        self.assertFalse(b.turnaround)
        b.pending[0] = ("good", "tag", now)
        b.piece("good", "tag", 0, base64.b64encode(raw).decode(), now+.2)
        self.assertAlmostEqual(b.estimate("good", now+1), .2)
        b.reset()
        self.assertEqual(set(b.turnaround), {"good"})
        self.assertNotIn("good", str(b.status()))
        self.assertEqual(b.estimate("good", now+91), 1.5)
        b.tick(Channel("good"), now+91)
        self.assertFalse(b.turnaround)
        b.turnaround["gone"] = (.3, now)
        b.tick(Channel("other"), now+1)
        self.assertFalse(b.turnaround)


if __name__ == "__main__":
    unittest.main()
