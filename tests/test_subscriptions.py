"""Local publisher, provider and reader with deterministic clocks. No external IO."""
import base64
import hashlib
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import asset_formats
import webassets
from bulletins import BLOCK, Board, verify
from test_bulletins import Channel, PNG


def encode(data):
    return base64.b64encode(data).decode()


CSS = b".mt-banner { color: #117733; font-weight: 700; }"
ROOT = "https://public.example.org"


class FormatTests(unittest.TestCase):
    def test_origin_and_version(self):
        raw = [base64.b64decode(PNG), CSS]
        files = list(map(encode, raw))
        pack = webassets.prepare(dict(origin=ROOT, expires=int(time.time())+100, files=files))
        token = "v2=" + hashlib.sha256(("\n".join(["meshtor-assets-v2", ROOT] +
                    [hashlib.sha256(i).hexdigest() for i in raw]) + "\n").encode()).hexdigest()
        self.assertEqual(pack[2], token)
        self.assertIn(".mt-banner{color:#117733;font-weight:700}", webassets.stylesheet(pack))
        headers = {"Cache-Control":"public, max-age=300", "MeshTor-Images":token}
        allowed = lambda: webassets.allowed(pack, ROOT+"/", 200, "text/html", headers.get)
        self.assertFalse(allowed())
        headers["MeshTor-Assets"] = token
        self.assertTrue(allowed())
        for name in ("Set-Cookie", "Vary", "WWW-Authenticate", "Content-Range"):
            headers[name] = ""
            self.assertFalse(allowed())
            del headers[name]

    def test_no_selectors_network_css_or_escapes(self):
        for text in [b"", b" ", CSS*200, b"body{color:#FFFFFF}", b".mt-a:visited{color:#abcdef}",
                     b".mt-a{background-image:url(//host)}", b".mt-a{color:var(--text)}",
                     b".mt-a{color:#000000!important}", b".mt-a{color:#ff00ff;position:absolute}",
                     b".mt-a{background-color:#aaaaaa} @import 'https://other.example.org'",
                     b".mt-a{font-weight:700; font-weight:100}", b".mt-a{color:\\000023abcdef}",
                     b".mt-x{color:#123456}\0", b"<svg></svg>", b"\xff", b".mt-a{font-weight:700}*"]:
            with self.subTest(text=text[:80]), self.assertRaises(ValueError):
                asset_formats.kind(text)

    def test_envelope_bounds(self):
        def box(name, value):
            return (len(value)+8).to_bytes(4, "big")+name+value

        def avif(w):
            ispe = box(b"ispe", bytes(4)+w.to_bytes(4, "big")+bytes([0,0,0,1]))
            info = box(b"iinf", b"\0\0\0\0\0\1av01")
            props = box(b"iprp", box(b"ipco", ispe+box(b"av1C", b"\x81")))
            return box(b"ftyp", b"avif")+box(b"meta", bytes(4)+info+props)+box(b"mdat", b"a")

        def webp(chunk):
            return b"RIFF"+(4+len(chunk)).to_bytes(4, "little")+b"WEBP"+chunk

        jpg = (b"\xff\xd8\xff\xc0\0\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00"
               b"\xff\xda\0\x08\x01\x01\0\0?\0\x02\xff\xd9")
        lossless = b"VP8L\x06\0\0\0\x2f\0\0\0\0\0"
        animated = b"VP8X\x0a\0\0\0\x02"+bytes(9)
        self.assertEqual(asset_formats.kind(jpg), "jpeg")
        self.assertEqual(asset_formats.kind(webp(lossless)), "webp")
        self.assertEqual(asset_formats.kind(avif(2048)), "avif")
        for data in [jpg[:-1], jpg[:7]+b"\x08\x01"+jpg[9:], webp(lossless*2), webp(animated+lossless),
                     webp(lossless[:-1]), avif(2049), avif(0), avif(1)+box(b"moov", b""),
                     avif(2)[:-1], avif(1).replace(b"avif",b"avis")]:
            with self.assertRaises(ValueError):
                asset_formats.kind(data)


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        self.pub, self.reader = Board(), Board()
        self.tx, self.rx = Channel("reader"), Channel("sender")
        self.clock = time.monotonic()
        self.data = dict(action="global-publish", title="Colors", public=True, updates=True,
                         files=[PNG, encode(CSS)], origin=ROOT)
        self.initial = self.offer()
        self.sub = dict(action="global-subscribe", id=self.pub.key, budget=1, consent=True)
        self.unsub = dict(action="global-unsubscribe", id=self.pub.key)
        self.open = dict(action="global-saved", id=self.pub.key, revision=1)

    def offer(self, **fields):
        if self.pub.meta:
            self.pub.change_public(dict(action="global-clear", id=self.pub.key))
        self.pub.change_public(dict(self.data, **fields))
        self.clock += 3
        self.pub.tick(self.tx, self.clock)
        result = self.tx.drain()[-1][1]
        self.reader.receive_public(self.rx, "sender", result, self.clock)
        return result

    def sync(self):
        self.reader.tick(self.rx, self.clock)
        batch = self.rx.drain()
        self.assertTrue(batch)
        for _, msg in batch:
            self.pub.receive_public(self.tx, "reader", msg, self.clock)
        for _, msg in self.tx.drain():
            self.reader.receive_public(self.rx, "sender", msg, self.clock+.1)
        self.reader.tick(self.rx, self.clock+.2)

    def test_no_implicit_download_and_require_real_consent(self):
        for changes in [dict(consent=False),dict(consent=1),dict(budget=0),dict(budget=True),
                        dict(budget=1000),dict(budget="2"),dict(id="x")]:
            with self.assertRaises(ValueError):
                self.reader.change_public(dict(self.sub, **changes))
        self.reader.tick(self.rx, self.clock)
        self.assertFalse(self.rx.drain())
        self.offer(updates=False)
        self.assertNotIn("revision", self.pub.meta["assets"])
        with self.assertRaises(ValueError):
            self.reader.change_public(dict(self.sub, id=self.pub.key))

    def test_pinned_updates_no_replay_no_automatic_upload(self):
        self.reader.change_public(self.sub)
        self.sync()
        self.assertEqual(self.reader.change_public(self.open)["files"], self.data["files"])
        self.assertFalse(self.reader.sharing or self.reader.meta or self.rx.drain())
        feed = self.reader.status()["subscriptions"][0]
        self.assertEqual(feed["contributors"], 1)
        self.assertFalse(feed["sync"])
        self.assertNotIn("files", feed)
        self.assertEqual(feed["remaining"], 1024**2-BLOCK)
        self.offer(files=[PNG])
        self.sync()
        with self.assertRaises(ValueError):
            self.reader.change_public(self.open)
        self.assertEqual(self.reader.change_public(dict(self.open, revision=2))["files"], [PNG])
        self.clock += 3
        self.reader.receive_public(self.rx, "sender", self.initial, self.clock)
        self.reader.tick(self.rx, self.clock)
        self.assertFalse(self.rx.drain())
        self.pub = Board()  # different signing key for the same origin
        for _ in range(3):
            self.offer()
        self.reader.tick(self.rx, self.clock)
        self.assertFalse(self.rx.drain())
        self.assertEqual(self.reader.status()["subscriptions"][0]["revision"], 2)
        self.reader.change_public(self.unsub)
        with self.assertRaises(ValueError):
            self.reader.change_public(dict(self.open, revision=2))

    def test_reject_tampering_expiry_and_cancel_mid_download(self):
        signed = self.pub.item
        signed[0]["assets"]["revision"] += 1
        with self.assertRaises(ValueError):
            verify(signed)
        self.reader.change_public(self.sub)
        self.reader.tick(self.rx, self.clock)
        self.assertTrue(self.reader.subscriptions.worker)
        self.assertTrue(self.reader.status()["subscriptions"][0]["sync"])
        self.reader.change_public(self.unsub)
        for _, msg in self.rx.drain():
            self.pub.receive_public(self.tx, "reader", msg, self.clock)
        for _, msg in self.tx.drain():
            self.reader.receive_public(self.rx, "sender", msg, self.clock+.1)
        self.assertFalse(self.reader.subscriptions.worker or self.reader.status()["subscriptions"])
        self.reader.change_public(self.sub)
        self.sync()
        with patch("time.time", return_value=time.time()+3605):
            self.assertFalse(self.reader.status()["subscriptions"])
            with self.assertRaises(ValueError):
                self.reader.change_public(self.open)

    def test_budget_reserves_retry_cost_and_preserves_last_complete_copy(self):
        self.reader.change_public(self.sub)
        self.sync()
        feed = self.reader.subscriptions.feeds[self.sub["id"]]
        feed.remaining = BLOCK
        self.offer(files=[PNG])
        self.reader.tick(self.rx, self.clock)
        self.assertEqual(len(self.rx.drain()), 1)
        self.assertEqual(feed.remaining, 0)
        self.reader.tick(self.rx, self.clock+11)
        self.assertFalse(self.reader.subscriptions.worker or self.rx.drain())
        self.offer()
        self.reader.tick(self.rx, self.clock+14)
        self.assertFalse(self.rx.drain())
        self.assertEqual(self.reader.change_public(self.open)["files"], self.data["files"])

    def test_single_worker_dedup_and_session_limit(self):
        self.reader.change_public(self.sub)
        with self.assertRaises(ValueError):
            self.reader.change_public(self.sub)
        for index in (2, 3, 4):
            self.offer(origin=f"https://s{index}.example.org")
            action = dict(self.sub, id=self.pub.key)
            if index < 4:
                self.reader.change_public(action)
            else:
                with self.assertRaises(ValueError):
                    self.reader.change_public(action)
        self.assertEqual(len(self.reader.status()["subscriptions"]), 3)
        self.reader.tick(self.rx, self.clock)
        self.assertFalse(self.rx.drain())  # No request to an unrelated provider.
        self.reader.subscriptions.expire(time.monotonic()+3601)
        self.assertFalse(self.reader.status()["subscriptions"])

    def test_foreground_priority_and_session_isolation(self):
        self.reader.change_public(self.sub)
        self.reader.change_public(dict(action="global-fetch", id=self.pub.key))
        self.reader.tick(self.rx, self.clock)
        self.assertFalse(self.reader.subscriptions.worker)
        self.assertEqual(len(self.rx.drain()), 1)
        self.reader.change_public(dict(action="global-clear", id=self.pub.key))
        self.sync()
        from hub import Hub
        hub = Hub("global", "/not-used")
        self.addCleanup(hub.close)
        hub.board = self.reader
        hub.records["other"] = {}
        with patch.object(hub, "routes"):
            hub.switch("other")
            hub.switch("global")
        self.assertFalse(hub.board.status()["subscriptions"])
        with self.assertRaises(ValueError):
            hub.board.change_public(self.open)

    def test_only_a_deliberate_same_origin_series_reuses_a_key(self):
        identity = self.pub.meta["pub"]
        self.offer()
        self.assertEqual(identity, self.pub.meta["pub"])
        self.offer(origin="https://other.example.org")
        self.assertNotEqual(identity, self.pub.meta["pub"])
        self.assertEqual(self.pub.meta["assets"]["revision"], 1)
        self.offer(updates=False)
        self.assertIsNone(self.pub.publisher)
        self.offer()
        self.assertNotEqual(identity, self.pub.meta["pub"])
        self.pub.tick(self.tx, self.clock + 3601)
        self.assertIsNone(self.pub.publisher)


if __name__ == "__main__":
    unittest.main()
