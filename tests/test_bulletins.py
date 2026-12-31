"""Local Global-page protocol tests. No Tor clients, credentials or external IO."""
import base64
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import MagicMock, patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import bulletins
from bulletins import Board, BLOCK, verify
from hub import Hub
import pages

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
BODY = "x" * (BLOCK-1) + "€" + "y" * (12 * BLOCK)


class Channel:
    def __init__(self, *peers):
        self.capable = self.peers = set(peers)
        self.buffer = []

    def post(self, peer, wire):
        assert peer in self.capable and peer != "*"
        assert wire.startswith(bulletins.PREFIX) and len(wire) <= 22528
        self.buffer.append((peer, wire))

    def drain(self):
        batch, self.buffer = self.buffer, []
        return batch


def publish(board, body=BODY, **fields):
    data = dict(action="global-publish", title="Field guide", public=True, body=body, image=PNG)
    board.change_public(dict(data, **fields))


class GlobalPages(unittest.TestCase):
    def setUp(self):
        self.now = time.monotonic()
        self.pub, self.rx = Board(), Board()
        self.source, self.reader = Channel("reader"), Channel("pub", "relay", "third")
        publish(self.pub)
        self.pub.tick(self.source, self.now)
        self.offer = self.source.drain()[0][1]
        self.enterContext(patch("bulletins.constrained", return_value=False))

    def receive(self, peer="pub"):
        self.rx.receive_public(self.reader, peer, self.offer, self.now)

    def fetch(self):
        self.rx.change_public(dict(action="global-fetch", id=self.pub.key))
        self.rx.tick(self.reader, self.now)

    def test_publication_is_explicit_ephemeral_and_detached_from_browsing(self):
        for fields in [dict(public=False), dict(image="not an image"), dict(title="bad\tname"),
                       dict(body=" " * 100), dict(body="x" * (bulletins.TEXT + 1))]:
            with self.assertRaises(ValueError):
                publish(Board(), **fields)
        second = Board()
        publish(second)
        self.assertNotEqual(self.pub.key, second.key)
        self.assertEqual(set(self.pub.item[0]), {"title", "pub", "hashes", "size", "text", "expires"})
        self.receive()
        self.rx.tick(self.reader, self.now)
        self.assertFalse(self.rx.blocks or self.reader.buffer or self.rx.sharing or self.rx.pending)
        self.assertIsNone(self.rx.status()["current"])
        self.assertNotIn(BODY[:64], self.offer)
        self.assertNotIn("pub", self.rx.status()["items"][0])
        self.rx.receive_public(self.reader, "legacy", self.offer, self.now)
        self.assertEqual(len(self.rx.listings), 1)

    def test_reject_changed_index_or_signature_and_expiry(self):
        for field, value in [("title","Other"), ("hashes",["a"*64]), ("text",-1),
                             ("size",10**9), ("expires",1), ("pub","x"), ("extra",True)]:
            item = deepcopy(self.pub.item)
            item[0][field] = value
            with self.assertRaises(ValueError):
                verify(item)
        with self.assertRaises(ValueError):
            verify([self.pub.item[0], "abc"])
        self.receive()
        self.fetch()
        with patch("time.time", return_value=time.time() + 3800):
            self.assertEqual(self.rx.status()["items"], [])
            self.assertIsNone(self.pub.status()["current"])
            self.assertFalse(self.pub.blocks or self.pub.sharing)
            self.assertFalse(self.rx.pending or self.rx.meta)

    def test_progressive_text_then_verified_image_and_relay_consent(self):
        self.receive()
        self.fetch()
        key = self.pub.key
        def act(name, **fields):
            return self.rx.change_public(dict(action="global-" + name, id=key, **fields))
        with self.assertRaises(ValueError):
            act("share", enabled=True)
        with self.assertRaises(ValueError):
            act("image")
        while not self.rx.complete:
            incoming = self.reader.drain()
            self.assertTrue(incoming)
            for peer, request in incoming:
                self.pub.receive_public(self.source, "reader", request, self.now)
            for _, frame in self.source.drain():
                self.rx.receive_public(self.reader, "pub", frame, self.now + .1)
                if len(self.rx.blocks) == 1:
                    self.assertEqual(act("read")["text"], "x" * (BLOCK - 1))
                    self.assertFalse(self.rx.complete)
                    self.assertLess(len(frame), 1000)
            self.rx.tick(self.reader, self.now + .15)
        self.assertEqual(act("read")["text"], BODY)
        self.assertEqual(act("read",offset=BLOCK)["text"], BODY[BLOCK:])
        self.assertEqual(act("image")["image"], PNG)
        self.assertFalse(self.rx.sharing or self.reader.buffer)
        act("share", enabled=True)
        self.rx.tick(self.reader, self.now + 1)
        self.assertEqual({msg for _,msg in self.reader.drain()}, {self.offer})
        act("share", enabled=False)
        self.rx.tick(self.reader, self.now + 2)
        self.assertTrue(all(json.loads(msg)[1] == "gone" for _,msg in self.reader.drain()))
        act("clear")
        self.assertFalse(self.rx.blocks or self.rx.sharing or self.rx.pending)
        with self.assertRaises(ValueError):
            act("read")

    def test_parallel_workers_and_silent_supplier(self):
        for neighbor in self.reader.peers:
            self.receive(neighbor)
        self.fetch()
        requests = self.reader.drain()
        self.assertEqual({p for p,_ in requests}, self.reader.peers)
        self.assertLessEqual(len(self.rx.pending), 8)
        blocked = requests[0][0]
        for peer, msg in requests:
            if peer != blocked:
                self.pub.receive_public(self.source, "reader", msg, self.now)
                for _, frame in self.source.drain():
                    self.rx.receive_public(self.reader, peer, frame, self.now + .2)
        self.rx.tick(self.reader, self.now + 7)
        self.assertFalse(any(peer == blocked for peer, _, _ in self.rx.pending.values()))
        self.assertTrue(any(self.rx.attempts[i] == 2 for i in self.rx.pending))
        self.assertEqual(len(self.rx.used), 2)

    def test_full_neighborhood_limits_refills_and_replaces_lost_source(self):
        for reduced, limit in ((False, 3), (True, 2)):
            with self.subTest(reduced=reduced), patch("bulletins.constrained", return_value=reduced):
                self.rx = Board()
                self.reader = Channel(*(str(i) for i in range(8)))
                for peer in self.reader.peers:
                    self.receive(peer)
                self.fetch()
                initial = {p for p, _ in self.reader.drain()}
                self.assertEqual(len(initial), limit)
                # One block finishes but this supplier is still busy. An idle
                # neighbor with no timing sample must not get a spare slot.
                peer, tag, _ = self.rx.pending[0]
                self.rx.piece(peer, tag, 0, base64.b64encode(self.pub.blocks[0]).decode(), self.now + 1.2)
                self.rx.tick(self.reader, self.now + 1.21)
                self.assertEqual({p for p, _, _ in self.rx.pending.values()}, initial)
                self.assertEqual(len(self.rx.pending), self.rx.window)
                self.assertTrue(all(p in initial for p, _ in self.reader.drain()))
                # No extra provider unless there is a free slot.
                self.reader.peers.remove(peer)
                self.rx.tick(self.reader, self.now + 1.3)
                active = {p for p, _, _ in self.rx.pending.values()}
                self.assertNotIn(peer, active)
                self.assertEqual(len(active), limit)
                self.assertEqual(len(active - initial), 1)

    def test_refill_keeps_the_active_limit_across_budget_changes(self):
        publisher = Board()
        publish(publisher, "z" * (32 * BLOCK), image="")
        peers = Channel(*(str(i) for i in range(8)))
        publisher.tick(self.source, self.now)
        offer = self.source.drain()[0][1]
        for reduced in (True, False):
            with self.subTest(reduced=reduced), patch("bulletins.constrained", return_value=reduced):
                receiver = Board()
                for peer in peers.peers:
                    receiver.receive_public(peers, peer, offer, self.now)
                receiver.change_public(dict(action="global-fetch", id=publisher.key))
                for i in range(32):
                    now = self.now + .04 * i
                    receiver.tick(peers, now)
                    if len(receiver.response) >= 2:
                        self.assertEqual(receiver.window, 4 if reduced else 12)
                    peers.drain()
                    active = {p for p, _, _ in receiver.pending.values()}
                    self.assertLessEqual(len(active), 2 if reduced else 3)
                    self.assertLessEqual(len(receiver.pending), receiver.window)
                    # Deliver one response at a time so every refill overlaps
                    # previous batches, including when a supplier is spent.
                    peer, tag, _ = receiver.pending[i]
                    frame = base64.b64encode(publisher.blocks[i]).decode()
                    receiver.piece(peer, tag, i, frame, now + .03)
                self.assertTrue(receiver.complete)
                self.assertEqual(receiver.prefix, publisher.prefix)
                if reduced:
                    self.assertGreater(len(receiver.used), 2)

    def test_reject_wrong_sender_bad_digest_and_expanding_data(self):
        for bad in (base64.b64encode(b"x" * (BLOCK - 1) + b"!").decode(),
                    "~" + base64.b64encode(zlib.compress(b"z" * (8 * BLOCK))).decode()):
            self.rx = Board()
            self.receive()
            self.fetch()
            peer, tag, _ = self.rx.pending[0]
            with self.assertRaises(ValueError):
                self.rx.piece("third", tag, 0, bad, self.now)
            self.assertIn(0, self.rx.pending)
            self.rx.piece(peer, tag, 0, bad, self.now)
            self.assertFalse(self.rx.blocks or self.rx.prefix)
            self.assertGreater(self.rx.failed[peer], self.now + 500)
        self.rx.change_public(dict(action="global-pause",id=self.pub.key))
        self.assertFalse(self.rx.pending or self.rx.fetching)

    def test_small_page_uses_one_source_and_respects_upload_budget(self):
        tx = Board()
        publish(tx, "Short note", image="")
        tx.tick(self.source, self.now)
        msg = self.source.drain()[0][1]
        for peer in self.reader.peers:
            self.rx.receive_public(self.reader, peer, msg, self.now)
        self.rx.change_public(dict(action="global-fetch",id=tx.key))
        self.rx.tick(self.reader, self.now)
        self.assertEqual(len(self.reader.drain()),1)
        with patch("bulletins.constrained",return_value=True):
            tx.tick(self.source, self.now + 6)
        self.assertEqual((tx.window,tx.quota,tx.limit),(4,16,24))
        for _ in range(16):
            tx.serve(self.source,"reader","0"*16,[0],self.now + 7)
        with self.assertRaises(ValueError):
            tx.serve(self.source,"reader","0"*16,[0],self.now + 7)
        tx.sent = tx.limit
        tx.budget.clear()
        with self.assertRaises(ValueError):
            tx.serve(self.source,"reader","0"*16,[0],self.now + 7)

    def test_public_post_requires_local_origin_token_and_explicit_consent(self):
        import http.client
        import threading
        import portal

        hub = Hub("global", "/not-used")
        self.addCleanup(hub.close)
        hub.public = MagicMock(ready=True)
        server = portal.LocalServer(hub, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        def send(path="/public-page", token=server.token, origin=None, **changes):
            conn = http.client.HTTPConnection(server.host, timeout=4)
            doc = dict(action="global-publish", generation=hub.generation, public=True,
                       title="News", body="hello" * 2000)
            headers = {"Content-Type":"application/json", "Origin":origin or "http://" + server.host,
                       "X-MeshTor":token}
            try:
                conn.request("POST", path, json.dumps(dict(doc, **changes)), headers)
                return conn.getresponse().status
            finally:
                conn.close()

        self.assertEqual(send(token="x"), 403)
        self.assertEqual(send(origin="https://example.org"), 403)
        self.assertEqual(send(public=False), 400)
        self.assertEqual(send(generation="old"), 400)
        self.assertEqual(send("/api"), 413)
        self.assertEqual(send("/collection"), 400)
        self.assertFalse(hub.board.sharing)
        self.assertEqual(send(), 200)
        self.assertTrue(hub.board.sharing)
        self.assertNotIn("hello", json.dumps(hub.state()))

    def test_no_copy_after_disconnect_or_pause_and_no_complete_on_wrong_image(self):
        self.receive()
        self.fetch()
        responses = []
        for _, request in self.reader.drain():
            self.pub.receive_public(self.source, "reader", request, self.now)
            responses.extend(self.source.drain())
        self.rx.change_public(dict(action="global-pause", id=self.pub.key))
        for _, frame in responses:
            self.rx.receive_public(self.reader, "pub", frame, self.now + .25)
        self.assertFalse(self.rx.blocks or self.rx.prefix)
        self.rx.change_public(dict(action="global-resume", id=self.pub.key))
        self.reader.peers.clear()
        self.rx.tick(self.reader, self.now + 1)
        self.assertFalse(self.rx.offers or self.rx.listings or self.rx.pending)
        self.rx.tick(self.reader, self.now + 220)
        self.assertTrue(self.rx.status()["current"]["paused"])
        self.rx.select(self.pub.key, self.pub.item, self.now)
        self.rx.blocks = self.pub.blocks.copy()
        self.rx.blocks[len(self.rx.blocks)-1] = b"bad"
        self.rx.advance()
        self.assertTrue(self.rx.bad_text)
        self.assertFalse(self.rx.blocks or self.rx.sharing or self.rx.prefix)

    def test_no_access_outside_selected_online_global(self):
        for mode in ("private","offline","global"):
            h = Hub(mode,"/not-used")
            h.public = MagicMock(ready=True)
            action = dict(action="global-publish", title="test", body="text", public=True, generation=h.generation)
            if mode != "global":
                with self.assertRaises(ValueError):
                    h.change(action)
                self.assertIsNone(h.state()["board"])
                continue
            h.change(action)
            self.assertTrue(h.board.sharing)
            h.routes = MagicMock()
            h.records["other"] = {}
            h.switch("other")
            self.assertFalse(h.board.blocks or h.board.sharing)
            with self.assertRaises(ValueError):
                h.change(dict(action, generation=h.generation))
            h.switch("global")
            with self.assertRaises(ValueError):
                h.change(action)
            h.record["web"] = False
            with self.assertRaises(ValueError):
                h.change(dict(action,generation=h.generation))
