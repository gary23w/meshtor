"""Adversarial collection inputs, transport limits and Debian verification."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from hub import Hub
from library import Library, BLOCK, MAX, FORMAT, pack, unpack, describe
import pages
import shared_apps


class Link:
    def __init__(self, *peers):
        self.peers = set(peers)
        self.sent = []

    def post(self, peer, payload):
        self.sent.append((peer, payload))


def file(name, raw):
    return dict(name=name, data=base64.b64encode(raw).decode())


class Collections(unittest.TestCase):
    def setUp(self):
        self.owner = pages.create("Publisher", "sky", False, False, "")
        self.viewer = pages.join(self.owner["token"], "", "", False)
        self.key = pages.details(self.owner["token"])["id"]
        self.tx, self.rx = Library(), Library()
        self.up, self.down = Link("reader"), Link("owner", "second", "third", "fourth")
        self.now = time.monotonic()
        self.raw = b"!<arch>\ndebian-binary " + bytes(range(256)) * 1011
        self.publication = dict(action="publish", public=True, title="Guide",
                                files=[file("hello_1.1-2_amd64.deb", self.raw), file("guide.md", b"# Sample\n"*400)])
        self.tx.change(self.key, True, self.publication)

    def index(self, nonce="a"*32):
        self.rx.challenges["owner"] = nonce
        self.tx.announce(self.owner, self.up, "reader", nonce, *self.rx.known("owner"))
        return self.up.sent.pop()[1]

    def receive(self, payload, peer="owner"):
        self.rx.receive(self.viewer, self.down, peer, payload, self.now)

    def act(self, action, **args):
        return self.rx.change(self.key, False, dict(id=self.rx.key, action=action, **args))

    def test_consent_and_safe_names(self):
        for override in (dict(public=1), dict(public=False), dict(source="https://example.org/?key=x"),
                         dict(files=[file("a.txt", b"X"), file("A.txt", b"x")]),
                         dict(files=[file(f"{n}.txt", b"a") for n in range(65)])):
            self.assertRaises(ValueError, self.tx.change, self.key, True, dict(self.publication, **override))
        self.assertRaises(ValueError, self.tx.change, self.key, False, self.publication)
        for name in ("../../a.md", "a/b.md", ".ssh", "thing.js", "--help.deb", "x.svg", "a\u202e.txt"):
            self.assertRaises(ValueError, pack, [file(name, self.raw)])
        self.assertRaises(ValueError, pack, [file("a.md", b"z"*524289)])
        self.assertRaises(ValueError, pack, [file("a.txt", b"\x00")])
        self.assertRaises(ValueError, pack, [file("x.png", b"arbitrary data")])

    def test_static_reader(self):
        body = b"""<h1>Page</h1><script>bad</script><style>url(https://ignored)</style>
        <a href="index.md" onclick="bad()">Guide</a><a href="//remote">Outside</a>
        <form>form data</form><iframe>frame</iframe><img src='https://ignored/x'>
        <a href="hello.deb">App</a>"""
        nodes = describe({"index.html": body, "index.md": b"hello", "hello.deb": self.raw})[0]["nodes"]
        self.assertEqual(nodes, [["h1", "Page", ""], ["p", "Guide", "index.md"],
                                 ["p", "Outside", ""], ["p", "App", ""]])
        self.assertRaises(ValueError, describe, {"a.html": b"<p>paragraph</p>"*1501})

    def test_bound_repeated_images(self):
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFAAH/VscvDQAAAABJRU5ErkJggg==")
        packed, total = pack([file("tiny.png", png), file("index.html", b'<img src="tiny.png">'*1000)])
        data = unpack(packed, 2, total)
        self.assertEqual(describe(data)[1]["nodes"], [["img", "", "tiny.png"]])
        self.assertRaises(ValueError, pack, [file("tiny.png", png.replace(b"IDAT", b"acTL"))])
        self.assertRaises(ValueError, pack, [file("tiny.png", png[:-2])])

    def test_strict_lengths(self):
        raw, size = pack([file("one.txt", b"hello"*1000)])
        self.assertLess(len(raw), 160)
        self.assertRaises(ValueError, unpack, raw+b"x", 1, size)
        self.assertRaises(ValueError, unpack, raw, 2, size)
        for part in (zlib.compress(b"x"*MAX), zlib.compress(b"x")+b"x", zlib.compress(b"x")[:-1]):
            packed = FORMAT + json.dumps([["a.txt", 1, len(part)]]).encode() + b"\n" + part
            self.assertRaises(ValueError, unpack, packed, 1, 1)

    def test_signed_index_compaction_and_replay(self):
        first = self.index()
        self.assertRaises(ValueError, self.receive, first.replace("Guide", "Phish"))
        self.receive(first)
        self.assertFalse(self.rx.known("second"))
        self.rx.tick(self.down, self.now)
        self.assertEqual(self.down.sent, [])
        self.assertFalse(self.rx.sharing)
        self.assertRaises(ValueError, self.act, "view")
        self.assertRaises(ValueError, self.act, "share", enabled=True)
        second = self.index("b"*32)
        self.assertLess(len(second), len(first)//2)
        self.assertRaises(ValueError, self.receive, first)
        self.assertRaises(ValueError, self.receive, second, "second")
        self.assertRaises(ValueError, self.receive, second.replace(self.rx.key, "0"*64))
        self.receive(second)
        self.assertRaises(ValueError, self.receive, second)
        self.assertEqual(self.rx.status()["received"], 0)
        self.tx.change(self.key, True, dict(action="withdraw", id=self.tx.key))
        self.receive(self.index("c"*32))
        self.assertIsNone(self.rx.status())
        self.assertFalse(self.rx.known("owner"))

    def test_cross_network_and_protocol(self):
        index = self.index()
        other = pages.create("Other", "sky", False, False, "")
        self.assertRaises(ValueError, self.rx.receive, {"token": other["token"]}, self.down,
                          "owner", index, self.now)
        self.assertRaises(ValueError, self.receive, index.replace("library1", "reading1"))
        self.assertRaises(ValueError, Library.validate, self.tx.meta, "0"*32)

    def test_switch_and_permission_changes_forget_collection(self):
        hub = Hub("private", "/nonexistent")
        self.addCleanup(hub.close)
        data = dict(self.publication, action="library-publish")
        self.assertRaises(ValueError, hub.change, dict(data, generation=hub.generation))
        hub.records[self.key] = self.owner
        hub.switch(self.key)
        generation = hub.generation
        hub.change(dict(data, generation=generation))
        info = hub.state()["collection"]
        self.assertNotIn("collection", hub.record)
        self.assertNotIn("files", info)
        hub.change(dict(action="preferences", generation=generation, web=True))
        self.assertIsNone(hub.state()["collection"])
        self.assertRaises(ValueError, hub.change, dict(action="library-view", generation=generation, id=info["id"]))
        hub.change(dict(data, generation=hub.generation))
        hub.switch("global")
        hub.switch(self.key)
        self.assertIsNone(hub.state()["collection"])
        hub.offline = True
        self.assertRaises(ValueError, hub.change, dict(data, generation=hub.generation))

    def test_churn_only_challenges_new_peer(self):
        hub = Hub("private", "/nonexistent")
        hub.records[self.key] = self.viewer
        hub.switch(self.key)
        room = hub.room = Link("owner")
        room.close = lambda: None
        room.lines = lambda: ()
        self.addCleanup(hub.close)
        hub.room_tick(self.now)
        self.assertEqual(len(room.sent), 1)
        nonce = hub.collection.challenges["owner"]

        def new_member():
            room.peers = {"owner", "member"}
            return ()

        room.lines = new_member
        hub.room_tick(self.now + 1)
        self.assertEqual([p for p, _ in room.sent], ["owner", "member"])
        self.assertEqual(nonce, hub.collection.challenges["owner"])
        hub.room_tick(self.now + 11)
        self.assertNotEqual(nonce, hub.collection.challenges["owner"])

    def test_verified_transfer_limits_and_purge(self):
        self.receive(self.index())
        for p in ("second", "third", "fourth"):
            self.receive(pages.wire(["library1", "have", self.rx.key]), p)
        self.act("sync")
        while self.rx.fetching:
            self.rx.tick(self.down, self.now)
            self.assertTrue(0 < len(self.rx.pending) <= 8)
            self.assertLessEqual(len({p[0] for p in self.rx.pending.values()}), 3)
            while self.down.sent:
                peer, request = self.down.sent.pop()
                self.tx.receive(self.owner, self.up, "reader", request, self.now)
                while self.up.sent:
                    self.receive(self.up.sent.pop()[1], peer)
        self.assertTrue(self.rx.complete)
        name, = self.act("catalog")["packages"]
        self.assertEqual(base64.b64decode(self.act("package", name=name)["data"]), self.raw)
        self.assertFalse(self.rx.sharing)
        self.act("share", enabled=True)
        self.assertTrue(self.rx.sharing)
        self.rx.until = self.now - 1
        self.assertIsNone(self.rx.status())
        self.assertFalse(self.rx.files or self.rx.blocks or self.rx.sharing)

    def test_incremental_consent_and_expiry(self):
        self.receive(self.index())
        self.act("sync")
        self.rx.blocks = self.tx.blocks.copy()
        self.rx.advance()
        self.act("share", enabled=True)
        self.publication["files"][1] = file("guide.md", b"Changed"*600)
        self.tx.change(self.key, True, self.publication)
        self.receive(self.index("c"*32))
        status = self.rx.status()
        self.assertGreater(status["reusable"], len(self.raw)-BLOCK)
        self.assertEqual(status["received"], 0)
        self.assertFalse(status["sharing"] or status["sync"])
        self.assertRaises(ValueError, self.act, "view")
        self.rx.tick(self.down, self.now)
        self.assertFalse(self.down.sent)
        self.act("sync")
        self.assertEqual(self.rx.status()["reused"], status["reusable"])
        self.rx.tick(self.down, self.now)
        self.assertEqual(len(self.rx.pending), 1)
        self.tx.receive(self.owner, self.up, "reader", self.down.sent.pop()[1], self.now)
        self.receive(self.up.sent.pop()[1])
        self.assertTrue(self.rx.complete)
        self.assertEqual(self.rx.files["guide.md"], b"Changed"*600)
        self.tx.change(self.key, True, self.publication)
        self.receive(self.index("d"*32))
        self.assertTrue(self.rx.reusable)
        self.rx.reuse_until = self.now-1
        self.assertEqual(self.rx.status()["reusable"], 0)
        self.act("sync")
        self.assertEqual(self.rx.blocks, {})

    def test_adaptive_window_and_pacing(self):
        self.rx.rate = {"slow": 500, "fast": 20000}
        options = ["slow", "fast", "new"]
        self.assertEqual(self.rx.schedule(options, range(20), self.now), ["fast", "new"])
        self.assertEqual(self.rx.allowance("fast", self.now, 96), 88)
        self.assertEqual(self.rx.allowance("fast", self.now+10, 8), 0)
        self.assertEqual(self.rx.schedule(["fast", "new"], [0], self.now+10), ["new"])
        self.assertEqual(self.rx.allowance("fast", self.now+11, 4), 4)

    def test_maximum_signed_collection(self):
        body = self.raw + bytes(MAX - len(self.raw))
        self.publication["files"] = [file("example.deb", body)]
        self.tx.change(self.key, True, self.publication)
        packet = self.index()
        self.assertLess(len(packet), self.rx.max_frame)
        self.receive(packet)
        self.act("sync")
        for step in range(180):
            if step % 12 == 0:
                self.receive(pages.wire(["library1", "have", self.rx.key]))
            self.rx.tick(self.down, self.now)
            self.assertLessEqual(len(self.rx.pending), 8)
            for peer, req in self.down.sent:
                self.tx.receive(self.owner, self.up, "reader", req, self.now)
                for _, response in self.up.sent:
                    self.receive(response, peer)
                self.up.sent.clear()
            self.down.sent.clear()
            if self.rx.complete:
                break
            self.now += .5
        self.assertTrue(self.rx.complete)
        self.assertEqual(self.rx.files["example.deb"], body)
        self.assertFalse(self.rx.sharing)
        self.assertRaises(ValueError, pack, [file("example.deb", body+b"!")])

    def test_bad_piece_and_upload_budget(self):
        self.receive(self.index())
        self.act("sync")
        self.rx.tick(self.down, self.now)
        _, req = self.down.sent.pop()
        self.tx.receive(self.owner, self.up, "reader", req, self.now)
        part = json.loads(self.up.sent[0][1])
        part[-1] = base64.b64encode(bytes(BLOCK)).decode()
        self.receive(pages.wire(part))
        self.assertFalse(self.rx.blocks or self.rx.files)
        self.assertIn("owner", self.rx.failed)
        # One get can now name fewer than four unique pieces. Exhaust the
        # actual block budget, independent of the amount of repetition.
        count = len(json.loads(req)[-1])
        self.assertTrue(1 <= count <= 4)
        for _ in range(96 // count - 1):
            self.tx.receive(self.owner, self.up, "reader", req, self.now)
        self.assertRaises(ValueError, self.tx.receive, self.owner, self.up, "reader", req, self.now)


class Installer(unittest.TestCase):
    def test_requires_exact_signed_candidate(self):
        data = b"package"
        record = f"Package: hello\nArchitecture: amd64\nVersion: 1.0\nSHA256: {sha256(data).hexdigest()}\nSize: 7\n"
        self.assertEqual(shared_apps.checked_version("hello", data, record), "1.0")
        for bad in (record.replace("amd64", "i386"), record.replace("hello", "other"),
                    record.replace("7\n", "9\n"), record + "Version: 1.0\n", record.replace("SHA256:", "MD5sum:")):
            self.assertRaises(ValueError, shared_apps.checked_version, "hello", data, bad)
        self.assertRaises(ValueError, shared_apps.checked_version, "hello", b"different", record)
        with patch("shared_apps.subprocess.run") as command:
            self.assertRaises(ValueError, shared_apps.authorize, "--option", data)
            command.assert_not_called()
            command.side_effect = OSError()
            self.assertRaises(OSError, shared_apps.authorize, "hello", data)
            self.assertEqual(command.call_count, 1)
            self.assertIn("--error-on=any", command.call_args.args[0])
