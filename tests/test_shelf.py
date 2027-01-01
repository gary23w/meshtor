from pathlib import Path
import base64
import zlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from shelf import Shelf, ALL, CHUNK, LIMIT, MEMORY, SPAN, INTERVAL, RETRY, safe_name


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.src = self.directory / "note.txt"
        self.dst = self.directory / "download"
        self.src.write_bytes(b"message" * CHUNK)
        self.wire, self.replies, self.events = [], [], []
        self.a = Shelf(lambda peer, e: self.wire.append((peer, e)), self.events.append)
        self.b = Shelf(lambda peer, e: self.replies.append((peer, e)), self.events.append)

    def offer(self, dest=ALL):
        fid = self.a.publish(self.src, dest)
        self.b.receive("alice", self.wire.pop()[1])
        self.b.request(("alice", fid), self.dst)
        return fid

    def test_snapshot_and_windowed_transfer(self):
        expected = self.src.read_bytes()
        fid = self.offer()
        self.src.write_bytes(b"later edit")
        step = 0
        while self.replies:
            address, req = self.replies.pop(0)
            self.assertEqual(address, "alice")
            step += 1
            with patch("shelf.time.monotonic", return_value=step):
                self.a.receive("bob", req)
            for recipient, payload in self.wire:
                self.assertEqual(recipient, "bob")
                self.b.receive("alice", payload)
            self.wire.clear()
        self.assertEqual(step, 2)
        self.assertEqual(self.dst.read_bytes(), expected)
        self.assertEqual(self.dst.stat().st_mode & 0o777, 0o600)
        self.assertIn("SHA-256", self.events[-1])
        self.a.unshare(fid)
        self.assertFalse(self.a.local)

    def test_fast_window_waits_for_publisher_budget_and_obeys_cancel(self):
        callbacks = []
        self.b.schedule = lambda delay, action: callbacks.append((delay, action))
        with patch("shelf.time.monotonic", return_value=10):
            self.offer()
            self.a.receive("bob", self.replies.pop()[1])
            for _, block in self.wire:
                self.b.receive("alice", block)
        self.assertFalse(self.replies)
        delay, resume = callbacks.pop()
        self.assertTrue(INTERVAL * 1000 <= delay <= INTERVAL * 1000 + 1)
        self.b.cancel("Cancelled")
        resume()
        self.assertFalse(self.replies or self.dst.exists())

    def test_bounded_independent_blocks(self):
        fid = self.offer()
        self.a.receive("bob", self.replies.pop()[1])
        first = self.wire[0][1]
        self.assertTrue(first["body"].startswith("~"))
        self.assertLess(len(first["body"]), 512)
        raw = base64.b64decode(first["body"][1:])
        for malformed in (raw[:-1], raw+b"x", raw+raw, zlib.compress(bytes(CHUNK+1)),
                          zlib.compress(bytes(CHUNK-1)), b"invalid"):
            event = dict(t="data", id=fid, offset=0, body="~"+base64.b64encode(malformed).decode())
            self.b.receive("alice", event)
            self.assertFalse(self.b.pending["buf"])
        self.b.receive("alice", first)
        self.assertEqual(self.b.pending["buf"], self.src.read_bytes()[:CHUNK])

    def test_direct_offer_cannot_be_fetched_by_other_peer(self):
        fid = self.offer("bob")
        self.a.sync({"bob", "carol"}, {"bob", "carol"})
        self.assertEqual([x[0] for x in self.wire], ["bob"])
        self.wire.clear()
        request = self.replies[0][1]
        self.a.receive("carol", request)
        self.assertEqual(self.wire, [])
        self.a.unshare(fid)
        self.b.receive("alice", self.wire.pop()[1])
        self.assertIsNone(self.b.pending)
        self.a.receive("bob", request)
        self.assertEqual(self.wire, [])

    def test_unsolicited_wrong_peer_and_out_of_order_bytes(self):
        fid = self.offer()
        event = dict(t="data", id=fid, offset=0, body=base64.b64encode(bytes(CHUNK)).decode())
        self.b.receive("mallory", event)
        self.b.receive("alice", dict(event, offset=CHUNK))
        self.b.receive("alice", dict(event, body="!"))
        self.assertFalse(self.b.pending["buf"])
        self.b.sync(set(), set())
        self.assertTrue(self.b.pending["paused"])
        self.b.receive("alice", event)
        self.assertFalse(self.b.pending["buf"])
        with patch("shelf.time.monotonic", return_value=self.b.pending["updated"] + 181):
            self.b.expire()
        self.assertIsNone(self.b.pending)
        self.assertFalse(self.dst.exists())

    def test_reconnect_resumes_exact_offer_and_ignores_old_window(self):
        expected = self.src.read_bytes()
        fid = self.offer()
        self.a.receive("bob", self.replies.pop()[1])
        self.b.receive("alice", self.wire[0][1])
        self.b.sync(set(), set())
        self.b.receive("alice", self.wire[1][1])
        self.assertEqual(self.b.pending["received"], CHUNK)
        self.wire.clear()
        self.a.sync({"bob"}, {"bob"})
        offer = self.wire.pop()[1]
        self.b.receive("mallory", offer)
        self.assertFalse(self.replies)
        self.b.receive("alice", offer)
        self.assertEqual(self.replies[0][1], dict(t="get", id=fid, offset=0))
        for offset in (0, SPAN):
            req = self.replies.pop()[1]
            self.assertEqual(req["offset"], offset)
            self.a.receive("bob", req)
            for _, event in self.wire:
                self.b.receive("alice", event)
            self.wire.clear()
        self.assertEqual(self.dst.read_bytes(), expected)

    def test_changed_offer_cancels_and_stalled_request_is_reissued(self):
        fid = self.offer()
        first = self.replies.pop()
        with patch("shelf.time.monotonic", return_value=self.b.pending["retried"] + RETRY + 1):
            self.b.expire()
            self.assertEqual(self.replies.pop(), first)
            self.b.expire()
            self.assertFalse(self.replies)
        self.b.sync(set(), set())
        self.b.receive("alice", dict(self.a.local[fid][2], sha="a" * 64))
        self.assertIsNone(self.b.pending)
        self.assertFalse(self.dst.exists())

    def test_large_file_streams_without_whole_file_buffers(self):
        with self.src.open("wb") as f:
            f.truncate(MEMORY + 111)
        fid = self.offer()
        self.addCleanup(self.a.unshare, fid)
        self.assertFalse(isinstance(self.a.local[fid][1], bytes))
        self.assertIsNotNone(self.b.pending["output"])
        step = 0
        while self.replies:
            self.assertFalse(self.b.pending["buf"])
            self.assertFalse(self.dst.exists())
            step += 1
            with patch("shelf.time.monotonic", return_value=step):
                self.a.receive("bob", self.replies.pop()[1])
                for _, event in self.wire:
                    self.b.receive("alice", event)
                self.wire.clear()
        self.assertEqual(self.dst.stat().st_size, MEMORY + 111)
        self.assertEqual(self.dst.stat().st_mode & 0o777, 0o600)
        self.assertFalse(list(self.directory.glob("*.part")))

    def test_streamed_edits_are_never_sent_and_partial_files_are_removed(self):
        with patch("shelf.MEMORY", 1):
            fid = self.offer()
        source = self.a.local[fid][1]
        partial = Path(self.b.pending["output"].name)
        self.assertTrue(partial.is_file())
        self.src.write_bytes(b"edited after offering")
        self.a.receive("bob", self.replies.pop()[1])
        self.assertTrue(source.file.closed)
        self.assertEqual(self.wire, [(ALL, dict(t="remove", id=fid))])
        self.b.receive("alice", self.wire[0][1])
        self.assertFalse(partial.exists() or self.dst.exists())

    def test_prefetch_is_bounded_and_late_callbacks_cannot_cross_a_pause(self):
        self.src.write_bytes(bytes(SPAN * 10))
        callbacks = []
        self.b.schedule = lambda ms, fn: callbacks.append(fn)
        with patch("shelf.time.monotonic", return_value=10):
            self.offer()
            self.a.receive("bob", self.replies.pop()[1])
            self.b.receive("alice", self.wire[0][1])
        with patch("shelf.time.monotonic", return_value=11):
            callbacks.pop()()
            self.assertEqual(self.replies.pop()[1]["offset"], SPAN)
            self.b.receive("alice", self.wire[1][1])
            self.b.sync(set(), set())
            callbacks.pop()()
            self.assertFalse(self.replies)

    def test_streamed_download_never_replaces_a_local_file(self):
        self.src.write_bytes(b"sent")
        with patch("shelf.MEMORY", 1):
            fid = self.offer()
        self.addCleanup(self.a.unshare, fid)
        self.dst.write_bytes(b"keep")
        self.a.receive("bob", self.replies.pop()[1])
        self.b.receive("alice", self.wire.pop()[1])
        self.assertEqual(self.dst.read_bytes(), b"keep")
        self.assertFalse(list(self.directory.glob("*.part")))

    def test_corruption_and_local_race(self):
        self.src.write_bytes(b"old")
        fid = self.offer()
        self.b.receive("alice", dict(t="data", id=fid, offset=0, body="YWJj"))
        self.assertFalse(self.dst.exists())
        self.assertIn("Integrity", self.events[-1])
        self.b.request(("alice", fid), self.dst)
        self.dst.write_bytes(b"local")
        self.b.receive("alice", dict(t="data", id=fid, offset=0, body="b2xk"))
        self.assertEqual(self.dst.read_bytes(), b"local")

    def test_names_symlinks_and_size_limits(self):
        for name in ("", ".secret", "../path", "x/y", "x\\y", "x:y", "-f", "hello\u202eexe", "x\n"):
            self.assertFalse(safe_name(name))
        symlink = self.directory / "pointer"
        symlink.symlink_to(self.src)
        with self.assertRaises(OSError):
            self.a.publish(symlink, ALL)
        with self.src.open("wb") as out:
            out.truncate(LIMIT + 1)
        with self.assertRaises(ValueError):
            self.a.publish(self.src, ALL)
        self.assertFalse(self.a.local)


if __name__ == "__main__":
    unittest.main()
