"""Publisher, malicious replica, expiry, isolation and out-of-order transfer checks."""
import base64
import http.client
import threading
import json
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from editions import BLOCK, LIMIT, Edition
from hub import Hub
from portal import LocalServer
import pages


class Link:
    def __init__(self, *peers):
        self.peers = set(peers)
        self.sent = []

    def post(self, peer, payload):
        self.sent.append((peer, payload))


class Copies(unittest.TestCase):
    def setUp(self):
        self.owner = pages.create("Publisher", "sky", False, False, "")
        self.viewer = pages.join(self.owner["token"], "", "", False)
        self.key = pages.details(self.owner["token"])["id"]
        self.tx, self.rx = Edition(), Edition()
        self.up, self.down = Link("reader"), Link("origin", "other", "third")
        self.now = time.monotonic()
        self.text = "a" * (BLOCK - 1) + "🌍" + "".join(chr(98+i) * BLOCK for i in range(7))
        self.tx.change(self.key, True, dict(action="publish", title="News", public=True,
                                            body=self.text, source="https://example.org/news"))

    def accept(self):
        nonce = "a" * 32
        self.rx.challenges["origin"] = nonce
        self.tx.announce(self.owner, self.up, "reader", nonce)
        _, index = self.up.sent.pop()
        self.receive(index)
        return index

    def receive(self, payload, peer="origin"):
        self.rx.receive(self.viewer, self.down, peer, payload, self.now)

    def change(self, action, **kw):
        return self.rx.change(self.key, False, dict(id=self.rx.key, action=action, **kw))

    def have(self, peer="other"):
        self.receive(pages.wire(["reading1", "have", self.rx.key]), peer)

    def responses(self, peer):
        query = next(payload for target, payload in self.down.sent if target == peer)
        self.down.sent.remove((peer, query))
        self.tx.receive(self.owner, self.up, "reader", query, self.now)
        result, self.up.sent = self.up.sent, []
        return [payload for _, payload in result]

    def test_no_automatic_read_or_seed(self):
        self.accept()
        self.rx.tick(self.down, self.now)
        self.assertEqual(self.down.sent, [])
        self.assertEqual(self.rx.status()["received"], 0)
        self.assertNotIn("body", self.rx.status())
        self.assertEqual(self.change("read-copy")["text"], "")
        self.assertRaises(pages.Problem, self.change, "share", enabled=True)
        self.assertRaises(pages.Problem, self.change, "withdraw")
        self.assertRaises(pages.Problem, self.rx.change, self.key, False,
                          dict(action="publish", title="News", body="private", public=True))

    def test_signature_replay_and_scope(self):
        index = self.accept()
        self.assertRaises(pages.Problem, self.receive, index)
        self.rx.challenges["origin"] = "a" * 32
        self.assertRaises(pages.Problem, self.receive, index.replace("News", "Spoof"))
        self.assertRaises(pages.Problem, self.receive, index, "other")
        other = pages.create("Other", "sky", False, False, "")
        self.assertRaises(pages.Problem, self.rx.receive, {"token": other["token"]}, self.down,
                          "origin", index, self.now)
        self.tx.meta["network"] = "0"*32
        self.assertRaises(pages.Problem, self.accept)

    def test_publisher_must_consent_and_supply_plain_public_data(self):
        for fields in ({"public": False}, {"public": 1}, {"body": " \n"},
                       {"body": "x"*(LIMIT + 1)}, {"body": "secret\u202e"},
                       {"source": "http://example.org/"}, {"source": "https://example.org/?token"},
                       {"source": "https://example.org/#token"}, {"source": "https://a:b@example.org/"},
                       {"source": "javascript:void(0)"}, {"source": "http://localhost:9173/"}):
            data = dict(action="publish", public=True, body="Readable", title="News")
            self.assertRaises(ValueError, self.tx.change, self.key, True, dict(data, **fields))

    def test_progressive_ordered_utf8_and_explicit_sharing(self):
        self.accept()
        self.have()
        self.have("third")
        self.change("sync")
        self.rx.tick(self.down, self.now)
        self.assertEqual(len(self.down.sent), 3)
        self.assertNotIn("example.org", repr(self.down.sent))
        self.assertNotIn("News", repr(self.down.sent))
        for part in self.responses("other"):
            self.receive(part, "other")
        self.assertFalse(self.rx.prefix)
        first, second, *rest = self.responses("origin")
        self.receive(first)
        self.assertEqual(self.rx.prefix, "a"*(BLOCK - 1))
        self.assertRaises(pages.Problem, self.receive, first)
        self.receive(second)
        self.assertIn("🌍", self.rx.prefix)
        for part in self.responses("third"):
            self.receive(part, "third")
        self.rx.tick(self.down, self.now)
        for part in rest:
            self.receive(part)
        self.assertTrue(self.rx.complete)
        self.assertEqual(self.change("read-copy")["text"], self.text)
        self.assertEqual(self.change("read-copy", offset=BLOCK - 1)["text"], self.text[BLOCK - 1:])
        for offset in (-1, True, 2 * LIMIT):
            self.assertRaises(pages.Problem, self.change, "read-copy", offset=offset)
        self.assertEqual(self.rx.status()["contributors"], 3)
        self.rx.tick(self.down, self.now)
        self.assertEqual(self.down.sent, [])
        self.change("share", enabled=True)
        self.rx.tick(self.down, self.now)
        self.assertEqual(len(self.down.sent), 3)
        self.change("discard")
        self.assertFalse(self.rx.prefix or self.rx.sharing or self.rx.blocks)

    def test_forgery_and_stall_reschedule_only_missing_blocks(self):
        self.accept()
        self.have()
        self.change("sync")
        self.rx.tick(self.down, self.now)
        parts = self.responses("origin")
        self.down.sent = [p for p in self.down.sent if p[0] != "origin"]
        self.receive(parts[0])
        bad = json.loads(self.responses("other")[0])
        bad[-1] = base64.b64encode(b"x"*BLOCK).decode()
        self.receive(pages.wire(bad), "other")
        self.assertEqual(list(self.rx.blocks), [0])
        self.rx.tick(self.down, self.now + 1)
        self.assertEqual({p for p, _ in self.down.sent}, {"origin"})
        self.assertNotIn(0, json.loads(self.down.sent[0][1])[-1])
        self.assertIn(4, json.loads(self.down.sent[0][1])[-1])
        self.have("third")
        self.down.sent.clear()
        self.rx.tick(self.down, self.now + 8)
        self.assertEqual({p for p, _ in self.down.sent}, {"third"})
        self.assertIn(1, json.loads(self.down.sent[0][1])[-1])
        self.assertRaises(pages.Problem, self.receive, parts[1])

    def test_expiry_and_revocation_erase_bytes(self):
        self.accept()
        self.change("sync")
        self.rx.tick(self.down, self.now)
        self.receive(self.responses("origin")[0])
        self.tx.change(self.key, True, dict(action="withdraw", id=self.tx.key))
        self.accept()
        self.assertIsNone(self.rx.status())
        self.assertFalse(self.rx.prefix or self.rx.blocks or self.rx.pending)
        self.tx.change(self.key, True, dict(action="publish", title="Demo", body="test", public=True))
        self.tx.until = self.now - 1
        self.assertIsNone(self.tx.status())
        self.assertFalse(self.tx.sharing or self.tx.blocks)

    def test_hub_isolation_and_generation(self):
        hub = Hub("private", "/nonexistent")
        self.addCleanup(hub.close)
        fields = dict(action="publish", title="Test", body="test", public=True)
        self.assertRaises(pages.Problem, hub.change, dict(generation=hub.generation, **fields))
        hub.records[self.key] = self.owner
        hub.switch(self.key)
        gen = hub.generation
        hub.change(dict(generation=gen, **fields))
        key = hub.state()["edition"]["id"]
        self.assertNotIn("edition", hub.record)
        hub.change(dict(action="preferences", generation=gen, web=True))
        self.assertIsNone(hub.state()["edition"])
        self.assertRaises(pages.Problem, hub.change, dict(action="read-copy", generation=gen, id=key))
        hub.change(dict(generation=hub.generation, **fields))
        hub.switch("global")
        self.assertIsNone(hub.state()["edition"])
        hub.switch(self.key)
        self.assertIsNone(hub.state()["edition"])
        hub.offline = True
        self.assertRaises(pages.Problem, hub.change, dict(generation=hub.generation, **fields))

    def test_adaptive_window_prefers_fast_reliable_source(self):
        self.accept()
        self.have()
        self.change("sync")
        self.rx.speeds.update(origin=2, other=.3)
        self.rx.tick(self.down, self.now)
        self.assertEqual(self.down.sent[0][0], "other")
        self.assertEqual(json.loads(self.down.sent[0][1])[-1], [0, 1, 2, 3])
        self.down.peers.remove("other")
        self.rx.tick(self.down, self.now + 1)
        self.assertNotIn("other", self.rx.offers)
        self.assertFalse(any(p[0] == "other" for p in self.rx.pending.values()))

    def test_bounded_pipelining_and_small_copy(self):
        self.tx.change(self.key, True, dict(action="publish", title="Large",
                                            body="".join(chr(65+i)*BLOCK for i in range(LIMIT//BLOCK)),
                                            public=True))
        self.accept()
        self.change("sync")
        self.rx.tick(self.down, self.now)
        self.assertEqual(len(self.rx.pending), 16)
        self.assertEqual(len(self.down.sent), 4)
        for part in self.responses("origin"):
            self.receive(part)
        self.rx.tick(self.down, self.now)
        self.assertEqual(sorted(self.rx.pending), list(range(4, 20)))
        self.tx.change(self.key, True, dict(action="publish", title="Small", body="x"*BLOCK, public=True))
        self.accept()
        self.assertFalse(self.rx.sync or self.rx.blocks)
        self.have()
        self.change("sync")
        self.down.sent.clear()
        self.rx.tick(self.down, self.now)
        self.assertEqual(len(self.down.sent), 1)

    def test_time_limit_requires_manual_resume(self):
        self.accept()
        self.change("sync")
        self.rx.tick(self.down, self.now)
        self.rx.tick(self.down, self.now + 61)
        self.assertFalse(self.rx.sync or self.rx.pending)
        self.assertFalse(self.rx.sharing)
        self.change("sync")
        self.assertTrue(self.rx.fetching)

    def test_idle_verified_source_recovers_stalled_tail_once(self):
        self.accept()
        self.have()
        self.change("sync")
        self.rx.tick(self.down, self.now)
        self.now += .5
        for part in self.responses("origin") + self.responses("origin"):
            self.receive(part)
        slow = self.responses("other")
        self.rx.tick(self.down, self.now + .5)
        self.assertFalse(self.down.sent)
        self.rx.tick(self.down, self.now + 1)
        self.assertEqual(len(self.down.sent), 1)
        self.assertEqual(json.loads(self.down.sent[0][1])[-1], [4, 5, 6, 7])
        replacement = self.responses("origin")
        self.receive(slow[0], "other")
        self.assertRaises(pages.Problem, self.receive, replacement[0])
        for piece in replacement[1:]:
            self.receive(piece)
        self.assertTrue(self.rx.complete)
        self.assertEqual(self.rx.prefix, self.text)
        self.assertLessEqual(max(self.rx.attempts.values()), 2)
        self.assertFalse(self.rx.late or self.rx.pending)

    def test_maximum_three_requests_per_missing_piece(self):
        self.accept()
        self.change("sync")
        self.rx.attempts[0] = 3
        self.rx.tick(self.down, self.now)
        self.assertTrue(self.rx.status()["paused"])
        self.assertFalse(self.down.sent)
        self.change("sync")
        self.rx.tick(self.down, self.now)
        self.assertFalse(self.rx.status()["paused"])
        self.assertEqual(self.rx.attempts[0], 1)

    def test_local_publish_post_has_separate_size_limit_and_authentication(self):
        hub = Hub("private", "/nonexistent")
        self.addCleanup(hub.close)
        hub.records[self.key] = self.owner
        hub.switch(self.key)
        server = LocalServer(hub, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        def post(path, token, **values):
            conn = http.client.HTTPConnection(server.host, timeout=3)
            try:
                conn.request("POST", path, json.dumps(dict(generation=hub.generation, **values)),
                             {"Origin": "http://" + server.host, "X-MeshTor": token,
                              "Content-Type": "application/json"})
                return conn.getresponse().status
            finally:
                conn.close()

        self.assertEqual(post("/publish", "guess", action="publish"), 403)
        self.assertEqual(post("/publish", server.token, action="state"), 400)
        data = dict(action="publish", title="News", body=self.text, public=True)
        self.assertEqual(post("/api", server.token, **data), 413)
        self.assertEqual(post("/publish", server.token, **data), 200)
        self.assertTrue(hub.edition.complete)
        self.assertNotIn(self.text, json.dumps(hub.state(), ensure_ascii=False))
        self.assertEqual(post("/collection", "guess", action="library-publish"), 403)
        self.assertEqual(post("/collection", server.token, action="state"), 400)
        self.assertEqual(post("/api", server.token, action="library-publish"), 400)
        self.assertEqual(post("/publish", server.token, action="library-publish"), 400)
        files = [dict(name="doc.txt", data=base64.b64encode(self.text.encode()).decode())]
        bundle = dict(action="library-publish", title="Manual", files=files, public=True)
        self.assertEqual(post("/api", server.token, **bundle), 413)
        self.assertEqual(post("/collection", server.token, **bundle), 200)
        self.assertTrue(hub.collection.complete)
        self.assertNotIn(files[0]["data"], json.dumps(hub.state()))
