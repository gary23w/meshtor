from pathlib import Path
import base64
import zlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from shelf import Shelf, ALL, CHUNK, LIMIT, MEMORY, SPAN, INTERVAL, FLOW_INTERVAL, MAX_AHEAD, PIPELINE, RETRY, safe_name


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

    def test_flow_credits_bound_the_pipeline_and_do_not_survive_a_pause(self):
        callbacks = []
        self.src.write_bytes(bytes(SPAN * 10))
        self.a.schedule = self.b.schedule = lambda ms, fn: callbacks.append((ms, fn))
        with patch("shelf.time.monotonic", return_value=10) as clock:
            fid = self.offer()
            req = self.replies.pop()[1]
            self.assertEqual(req, dict(t="get", id=fid, offset=0, flow=""))
            self.a.receive("bob", req)
            first = self.wire[0][1]
            self.b.receive("alice", first)
            for number in range(1, MAX_AHEAD):
                ms, fn = callbacks.pop()
                self.assertLessEqual(ms, FLOW_INTERVAL * 1000 + 1)
                clock.return_value += ms / 1000
                fn()
                following = self.replies.pop()[1]
                self.assertEqual(following["offset"], SPAN * number)
                self.assertEqual(following["flow"], first["ticket"])
                self.a.receive("bob", following)
            self.assertFalse(callbacks or self.replies)
            self.assertEqual(len(self.wire), MAX_AHEAD * SPAN // CHUNK)
            for _, block in self.wire[1:4]:
                self.b.receive("alice", block)
            self.b.sync(set(), set())
            self.a.sync(set(), set())
            callbacks.pop()[1]()
            self.assertFalse(self.replies or self.a.streams)
            clock.return_value += 1
            self.b.receive("alice", self.a.local[fid][2])
            self.assertEqual(self.replies.pop()[1], dict(t="get", id=fid, offset=SPAN, flow=""))

    def test_second_request_can_cross_first_reply_with_no_early_fast_credit(self):
        self.src.write_bytes(bytes(SPAN * 6))
        callbacks = []
        self.a.schedule = self.b.schedule = lambda ms, fn: callbacks.append(fn)
        with patch("shelf.time.monotonic", return_value=10) as clock:
            fid = self.offer()
            clock.return_value += FLOW_INTERVAL + .001
            callbacks.pop()()
            self.assertFalse(callbacks)
            self.assertEqual([request["offset"] for _, request in self.replies], [0, SPAN])
            for _, request in self.replies:
                self.assertEqual(request["flow"], "")
                self.a.receive("bob", request)
            self.assertEqual(len(self.wire), 8)
            self.replies.clear()
            clock.return_value += .5
            self.b.receive("alice", self.wire[0][1])
            req = self.replies.pop()[1]
            self.assertEqual(req["offset"], 2 * SPAN)
            self.assertIn(req["flow"], self.a.streams["bob"]["receipts"])
            self.a.receive("bob", req)
            self.assertEqual(len(self.wire), 12)

    def test_long_path_needs_receipts_and_resets_on_a_new_connection(self):
        self.src.write_bytes(bytes(SPAN * 18))
        tasks = []
        self.a.schedule = self.b.schedule = lambda ms, fn: tasks.append((ms, fn))
        with patch("shelf.time.monotonic", return_value=10) as clock:
            fid = self.offer()
            self.assertTrue(self.b.pending["meta"]["lead"])
            self.assertEqual(self.b.pending["ahead"], 2)
            for index in range(8):
                if not self.replies:
                    ms, fn = tasks.pop(0)
                    clock.return_value += ms / 1000
                    fn()
                _, req = self.replies.pop(0)
                self.assertEqual(req["offset"], SPAN * index)
                self.a.receive("bob", req)
                if index == 0:
                    clock.return_value += .9
                for _, event in self.wire:
                    self.b.receive("alice", event)
                self.wire.clear()
                self.assertEqual(self.b.pending["ahead"], min(PIPELINE, MAX_AHEAD + index))
            self.b.sync(set(), set())
            self.a.sync(set(), set())
            offer = self.a.local[fid][2].copy()
            del offer["lead"]  # an older peer after restart
            clock.return_value += 1
            self.b.receive("alice", offer)
            self.assertFalse(self.b.pending["meta"]["lead"])
            self.assertEqual(self.b.pending["ahead"], 1)
            self.assertEqual(self.b.pending["cap"], MAX_AHEAD)
            self.assertEqual(self.b.pending["proof"], "")
            _, req = self.replies.pop(0)
            self.a.receive("bob", req)
            for _, event in self.wire:
                self.b.receive("alice", event)
            self.assertEqual(self.b.pending["ahead"], MAX_AHEAD)

    def test_slow_or_restarted_transfer_keeps_the_four_window_limit(self):
        for delay, gap, epoch in ((.9, .4, 0), (.1, .06, 0), (.9, .08, 1), (3, .1, 0)):
            p = dict(started=0, epoch=epoch, lead=MAX_AHEAD, cap=MAX_AHEAD)
            for i in range(12):
                Shelf._tune(p, i * SPAN, delay + i * gap)
            self.assertEqual(p["lead"], MAX_AHEAD)

    def test_newly_congested_reply_shrinks_the_request_queue(self):
        self.src.write_bytes(bytes(SPAN * 8))
        tasks = []
        self.a.schedule = self.b.schedule = lambda ms, fn: tasks.append((ms, fn))
        with patch("shelf.time.monotonic", return_value=10) as clock:
            self.offer()
            _, req = self.replies.pop()
            self.a.receive("bob", req)
            clock.return_value += .9
            for _, event in self.wire:
                self.b.receive("alice", event)
            self.wire.clear()
            ms, fn = tasks.pop(0)
            clock.return_value += ms / 1000
            fn()
            self.a.receive("bob", self.replies.pop()[1])
            self.b.receive("alice", self.wire[0][1])
            self.assertGreater(self.b.pending["lead"], MAX_AHEAD)
            for _, event in self.wire[1:]:
                clock.return_value += .15
                self.b.receive("alice", event)
            self.assertEqual(self.b.pending["lead"], MAX_AHEAD)
            self.assertEqual(self.b.pending["cap"], MAX_AHEAD)

    def test_larger_receipt_history_never_extends_a_single_proof(self):
        self.a.schedule = lambda ms, fn: None
        fid = "d" * 24
        proof = self.a._admit("bob", fid, 0, "", 10)
        for i in range(1, MAX_AHEAD + 1):
            self.assertTrue(self.a._admit("bob", fid, i * SPAN, proof, 10 + i * .1))
        self.assertFalse(self.a._admit("bob", fid, (MAX_AHEAD + 1) * SPAN, proof, 11))
        current = self.a.streams["bob"]["receipts"][-1]
        self.assertTrue(self.a._admit("bob", fid, (MAX_AHEAD + 1) * SPAN, current, 11))
        self.assertNotIn(proof, self.a.streams["bob"]["receipts"])

    def test_first_block_gap_does_not_wait_for_the_stall_timer(self):
        callbacks = []
        self.a.schedule = self.b.schedule = lambda ms, fn: callbacks.append(fn)
        with patch("shelf.time.monotonic", return_value=10) as clock:
            self.offer()
            _, first = self.replies.pop()
            self.a.receive("bob", first)
            clock.return_value += .5
            for _, event in self.wire[1:]:
                self.b.receive("alice", event)
            self.assertEqual(self.b.pending["received"], 0)
            self.assertEqual(self.replies, [("alice", first)])
            for callback in callbacks:
                callback()
            self.assertEqual(len(self.replies), 1)

    def test_receipts_cannot_raise_the_replay_or_cross_peer_budget(self):
        self.a.schedule = lambda delay, fn: None
        with patch("shelf.time.monotonic", return_value=10):
            self.src.write_bytes(bytes(SPAN * 10))
            fid = self.offer()
            first = dict(t="get", id=fid, offset=0, flow="")
            self.a.receive("bob", first)
            receipt = self.wire[0][1]["ticket"]
            for peer in ("bob", "carol"):
                for _ in range(12):
                    self.a.receive(peer, dict(first, flow=receipt))
                count = sum(1 for who, e in self.wire if who == peer)
                self.assertIn(count, (8, 12))  # original bucket permits at most three windows
            sent = len(self.wire)
            self.a.receive("carol", dict(first, flow=receipt, offset=SPAN))
            self.assertEqual(len(self.wire), sent)
            self.a.unshare(fid)
            self.assertFalse(self.a.streams)

    def test_new_reader_with_legacy_publisher_and_reverse(self):
        for publisher in (self.a, self.b):
            publisher.schedule = lambda delay, fn: self.fail("no scheduling for one block")
            self.src.write_bytes(b"ordinary")
            fid = self.offer()
            get = self.replies.pop()[1]
            self.assertNotIn("flow", get)
            self.a.receive("bob", get)
            payload = self.wire.pop()[1]
            self.assertNotIn("ticket", payload)
            self.b.receive("alice", payload)
            self.assertEqual(self.dst.read_bytes(), b"ordinary")
            self.dst.unlink()
            publisher.schedule = None

    def test_a_gap_restarts_the_window_once_without_accepting_later_bytes(self):
        callbacks = []
        self.a.schedule = self.b.schedule = lambda ms, fn: callbacks.append(fn)
        with patch("shelf.time.monotonic", return_value=10) as clock:
            fid = self.offer()
            self.a.receive("bob", self.replies.pop()[1])
            self.b.receive("alice", self.wire[0][1])
            clock.return_value = 10.3
            for _ in range(8):
                self.b.receive("alice", self.wire[2][1])
            self.assertEqual(self.b.pending["received"], CHUNK)
            self.assertEqual(self.replies, [("alice", dict(t="get", id=fid, offset=0, flow="", skip=1))])
            callbacks.pop()()
            self.assertEqual(len(self.replies), 1)
            self.wire.clear()
            self.a.receive("bob", self.replies.pop()[1])
            clock.return_value = 10.55
            self.assertEqual([e["offset"] for _, e in self.wire], [CHUNK, 2 * CHUNK, 3 * CHUNK])
            for _, event in self.wire[:2]:
                self.b.receive("alice", event)
            self.assertFalse(self.replies or callbacks)
            self.b.receive("alice", self.wire[2][1])
            self.assertEqual(self.replies, [("alice", dict(t="get", id=fid, offset=SPAN, flow=""))])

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

    def test_open_window_pauses_expiry_and_resumes_at_first_missing_block(self):
        callbacks = []
        self.a.schedule = self.b.schedule = lambda ms, fn: callbacks.append(fn)
        self.b.wait_offline = True
        with patch("shelf.time.monotonic", return_value=10) as clock:
            fid = self.offer("bob")
            self.a.receive("bob", self.replies.pop()[1])
            for _, event in self.wire[:2]:
                self.b.receive("alice", event)
            self.wire.clear()
            self.a.sync(set(), set())
            self.b.sync(set(), set())
            clock.return_value = 910
            self.b.sync({"other"}, {"other"})
            self.b.expire()
            self.assertEqual(self.b.pending["received"], 2 * CHUNK)
            self.assertFalse(self.dst.exists())
            self.a.sync({"bob"}, {"bob"})
            self.b.sync({"alice"}, {"alice"})
            offer = self.wire.pop()[1]
            self.b.receive("other", offer)
            self.assertFalse(self.replies)
            self.b.receive("alice", offer)
            req = self.replies.pop()[1]
            self.assertEqual(req, dict(t="get", id=fid, offset=0, flow="", skip=2))
            self.a.receive("bob", req)
            self.assertEqual([e["offset"] for _, e in self.wire], [2 * CHUNK, 3 * CHUNK])
            for _, event in self.wire:
                self.b.receive("alice", event)
            self.assertEqual(self.b.pending["received"], SPAN)
            self.wire.clear()
            clock.return_value += 1
            self.b.expire()
            for callback in callbacks:
                callback()
            self.assertEqual(len(self.replies), 1)
            self.a.receive("bob", self.replies.pop()[1])
            for _, event in self.wire:
                self.b.receive("alice", event)
            self.assertEqual(self.dst.read_bytes(), self.src.read_bytes())

    def test_window_still_times_out_if_original_peer_stops_sending(self):
        self.b.wait_offline = True
        self.offer()
        now = self.b.pending["updated"]
        self.b.sync(set(), set())
        with patch("shelf.time.monotonic", return_value=now + 600):
            self.b.sync({"alice"}, {"alice"})
            self.b.expire()
            self.assertIsNotNone(self.b.pending)
        with patch("shelf.time.monotonic", return_value=now + 781):
            self.b.expire()
            self.assertIsNone(self.b.pending)

    def test_skip_cannot_expand_or_move_the_requested_window(self):
        fid = self.offer("bob")
        for skip in (-1, 4, 1000, False, 1.25, "1"):
            self.a.receive("bob", dict(t="get", id=fid, offset=0, flow="", skip=skip))
        self.a.receive("bob", dict(t="get", id=fid, offset=SPAN, flow="", skip=3))
        self.assertFalse(self.wire)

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
