"""Opt-in image distribution, authorization and HTML fallback tests."""
import base64
from copy import deepcopy
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from assets_site import fixtures
from bulletins import Board, verify
from test_bulletins import Channel
import webassets


class WebsiteImages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = "https://public.example.org"
        cls.html, cls.blobs, cls.expected = fixtures(cls.root)
        cls.files = [base64.b64encode(b).decode() for b in cls.blobs]

    def setUp(self):
        self.publisher = Board()
        self.publish = dict(action="global-publish", public=True, title="Public images",
                            origin=self.root, files=self.files)
        self.publisher.change_public(self.publish)
        self.data = self.publisher.change_public(dict(action="global-images", id=self.publisher.key))
        self.pack = webassets.prepare(self.data)
        self.headers = {"Cache-Control": "public, max-age=300", "MeshTor-Images": "v1=" + self.expected}

    def test_bound_to_origin_and_order(self):
        self.assertEqual(self.publisher.image_token, self.headers["MeshTor-Images"])
        css = webassets.stylesheet(self.pack)
        self.assertEqual(css.count("data:image/png;base64,"), 2)
        self.assertNotIn("https:", css)
        for blob in self.blobs:
            rule = "--meshtor-png-" + webassets.digest(blob)
            self.assertIn(rule, css)
            self.assertIn(rule.encode(), self.html)
        self.assertNotEqual(self.pack[2], webassets.token(self.root, reversed(self.blobs)))
        self.assertNotEqual(self.pack[2], webassets.token("https://other.example.org", self.blobs))
        with self.assertRaises(ValueError):
            self.publisher.change_public(dict(action="global-image", id=self.publisher.key))

    def test_no_private_routes_queries_credentials_or_malformed_pack(self):
        for origin in ["http://public.example.org", "https://a.onion", "https://127.0.0.1",
                       "https://a.mesh", "https://n.local", "https://a.example.org:8443",
                       self.root + "/login", self.root + "/?q=x", self.root + "#private",
                       "https://user@www.example.org", "HTTPS://PUBLIC.EXAMPLE.ORG"]:
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                webassets.origin(origin)
        for changes in [dict(public=False), dict(files=[]), dict(files=self.files * 3),
                        dict(files=["x"]*9), dict(files=[base64.b64encode(b"<script>"*10).decode()]),
                        dict(files=["%"]), dict(body="secret"), dict(image=self.files[0])]:
            with self.assertRaises(ValueError):
                Board().change_public(dict(self.publish, **changes))

    def test_missing_ambiguous_or_personalized_response_falls_back(self):
        def allows(uri=self.root + "/", status=200, mime="text/html", **changes):
            return webassets.allowed(self.pack, uri, status, mime, dict(self.headers, **changes).get)
        self.assertTrue(allows())
        for uri in (self.root + "/other", self.root + "/?q=x", "https://other.example.org/"):
            self.assertFalse(allows(uri))
        for status in (206, 302, 304, 401, 403, 503):
            self.assertFalse(allows(status=status))
        for cache in (None, "no-cache", "public, max-age=0", "private, max-age=30",
                      "public, max-age=300, no-store", "public, max-age=20, private"):
            self.assertFalse(allows(**{"Cache-Control": cache}))
        for key in ("Set-Cookie", "Vary", "Content-Range", "WWW-Authenticate"):
            self.assertFalse(allows(**{key: "present"}))
        for token in (None, "", self.pack[2] + ", " + self.pack[2], "v1=" + "0"*64):
            self.assertFalse(allows(**{"MeshTor-Images": token}))
        self.assertFalse(allows(mime="image/png"))
        with patch("time.time", return_value=time.time()+3700):
            self.assertFalse(allows())
            with self.assertRaises(ValueError):
                webassets.prepare(self.data)
            with self.assertRaises(ValueError):
                self.publisher.change_public(dict(action="global-images", id=self.publisher.key))

    def test_signed_layout_and_size_limits(self):
        for changes in (dict(origin="https://other.example.org"), dict(sizes=[False]),
                        dict(sizes=[1, 10**12]), dict(url="secret")):
            altered = deepcopy(self.publisher.item)
            altered[0]["assets"].update(changes)
            with self.assertRaises(ValueError):
                verify(altered)
        with self.assertRaises(ValueError):
            webassets.prepare(dict(self.data, files=["?"*64]))

    @patch("bulletins.constrained", return_value=False)
    def test_no_automatic_download_or_share_and_no_partial_handoff(self, _):
        provider, reader = Channel("viewer"), Channel("publisher")
        viewer = Board()
        now = time.monotonic()
        self.publisher.tick(provider, now)
        viewer.receive_public(reader, "publisher", provider.drain()[0][1], now)
        viewer.tick(reader, now)
        self.assertFalse(viewer.meta or viewer.blocks or reader.buffer)
        self.assertEqual(viewer.status()["items"][0]["origin"], self.root)
        viewer.change_public(dict(action="global-fetch", id=self.publisher.key))
        for _ in range(12):
            if viewer.complete:
                break
            with self.assertRaises(ValueError):
                viewer.change_public(dict(action="global-images", id=self.publisher.key))
            viewer.tick(reader, now)
            for _, request in reader.drain():
                self.publisher.receive_public(provider, "viewer", request, now)
                for _, reply in provider.drain():
                    viewer.receive_public(reader, "publisher", reply, now + .2)
            now += .25
        self.assertTrue(viewer.complete)
        self.assertFalse(viewer.sharing)
        self.assertEqual(viewer.change_public(dict(action="global-images", id=viewer.key)), self.data)
        self.assertFalse(reader.buffer)
        self.assertNotIn(self.files[0], str(viewer.status()))
        viewer.change_public(dict(action="global-clear", id=viewer.key))
        self.assertFalse(viewer.image_token or viewer.blocks)


if __name__ == "__main__":
    unittest.main()
