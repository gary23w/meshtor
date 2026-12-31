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
from site_images import build, sites, write_outputs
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

    def test_mirrors_reuse_bytes_but_require_live_approval_for_each_origin(self):
        mirror = "http://5ekxbftvqg26oir5wle3p27ax3wksbxcecnm6oemju7bjra2pn26s3qd.onion"
        generated = sites(ORIGIN, self.paths, "/art/", [mirror, "https://cdn.example.org/"])
        main = next(generated)
        self.cover.unlink()
        onion, other = generated
        self.assertEqual([row[0] for row in (main, onion, other)], [".", "mirror-1", "mirror-2"])
        packs = []
        for folder, root, data in (main, onion, other):
            bundle = json.loads(data["site.mtpack"])
            self.assertEqual(bundle["origin"], root)
            self.assertEqual(data["meshtor.css"], main[2]["meshtor.css"])
            write_outputs(self.folder / folder, data, False)
            write_outputs(self.folder / folder, data, True)
            packs.append(webassets.prepare(dict(bundle, expires=int(time.time())+60)))
        self.assertEqual(len({p[2] for p in packs}), 3)
        for pack in packs:
            self.assertEqual(pack[3], packs[0][3])
            for response in packs:
                headers = {"MeshTor-Assets": response[2], "Cache-Control":"max-age=60, public"}
                permitted = webassets.allowed(pack, response[0]+"/", 200, "text/html", headers.get)
                self.assertEqual(permitted, pack[0] == response[0])
                if pack != response:
                    self.assertFalse(webassets.allowed(pack, pack[0]+"/", 200, "text/html", headers.get))

    def test_mirrors_require_distinct_safe_roots(self):
        for invalid in [[ORIGIN+"/"], ["http://a.example.org"], ["https://cdn.example.org/path"],
                        ["https://a.example.org"]*9, ["https://localhost"], ["http://wrong.onion"]]:
            with self.assertRaises(ValueError):
                list(sites(ORIGIN, self.paths, "/", invalid))

    def test_public_cache_directives_are_exact_and_order_independent(self):
        for cache in ("public,max-age=3", "MAX-AGE=12, PUBLIC", " public\t,\tmax-age=600 "):
            self.assertTrue(webassets.public_lifetime(cache))
        for cache in (None, "public", "max-age=3", "public,public", "public,max-age=1,max-age=1",
                      "max-age=300, public, private", "public, max-age=0", "private, max-age=3",
                      "no-store,public,max-age=1", "public,max-age=1,", "public,\nmax-age=1",
                      "public,max-age=0002", "public, max-age=3, no-cache"):
            self.assertFalse(webassets.public_lifetime(cache))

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
