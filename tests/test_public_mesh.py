"""Exercise the signed transport across real Relay instances without Tor."""
import json
from pathlib import Path
import socket
import sys
import unittest
from collections import deque
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import pages
from discussions import Discussions, line, post_id
from hub import Hub, Stream
from public_mesh import Relay, HOPS, MAX_PACKET, MAX_RECENT, MAX_ROUTES, MAX_SEEN, LIMITS, RECOVERY, branches


class Wire:
    def __init__(self, *targets):
        self.capable = self.relays = set(targets)
        self.peers = self.capable.copy()
        self.packets = []
        self.lines = []

    def post(self, target, raw):
        if target.startswith("~"):
            self.lines.append((target[1:33], target[34:], raw))
        else:
            assert target in self.capable and len(raw) <= MAX_PACKET
            self.packets.append((target, raw))


class Mesh(unittest.TestCase):
    def setUp(self):
        self.site = pages.create("Town", "sky", True, False, "")
        self.origin = Relay()
        self.a = Wire("b")
        self.b = Wire("a", "c")
        self.c = Wire("b")
        self.question = line("Who is here?", "GuestA")
        self.origin.publish(self.a, "a", self.question, 100, 1)
        self.packet = self.a.packets.pop()[1]

    def test_long_path_reply_and_owner_listing(self):
        nodes = {str(i): Relay() for i in range(13)}
        wires = {p: Wire(*(str(i) for i in (int(p)-1, int(p)+1) if str(i) in nodes))
                 for p in nodes}

        def deliver(first):
            seen = {}
            pending = deque([first])
            while pending:
                peer = pending.popleft()
                while wires[peer].packets:
                    dest, raw = wires[peer].packets.pop()
                    self.assertNotIn(dest, seen)
                    seen[dest] = nodes[dest].receive(wires[dest], peer, raw, 101, 4)
                    pending.append(dest)
            self.assertEqual(len(seen), 12)
            return seen

        nodes["0"].publish(wires["0"], "0", self.question, 100, 1)
        deliver("0")
        # The direct broadcast might have been lost. Chat coalesces the two copies.
        self.assertEqual(wires["1"].lines[0][1:], (post_id("0", self.question), self.question))
        author, tag, body = wires["12"].lines.pop()
        view = Discussions()
        post = view.receive(author, body, relay_id=tag)
        self.assertEqual(post.topic, post_id("0", self.question))
        self.assertFalse(post.peer)
        self.assertFalse(view.names)
        answer = line("I am", "GuestC", post.topic)
        nodes["12"].publish(wires["12"], "12", answer, 100, 3)
        deliver("12")
        author, tag, body = wires["0"].lines.pop()
        start = Discussions()
        reply = start.receive(author, body, relay_id=tag)
        self.assertEqual(reply.topic, post.topic)
        start.receive("0", self.question, mine=True)
        self.assertEqual(start.topics[post.topic].first.body, "Who is here?")
        self.assertEqual(start.topics[post.topic].latest.body, "I am")
        nodes["0"].advertise(wires["0"], self.site, 100, 3)
        ads = deliver("0")
        self.assertFalse(ads["1"][1]["via"])
        self.assertTrue(ads["12"][1]["via"])
        opened = pages.join(ads["12"][1]["token"], "", "", False)
        self.assertEqual(opened["secret"], self.site["secret"])

    def test_forgery_replay_expiry_and_bounds(self):
        middle = Relay()
        middle.receive(self.b, "a", self.packet, 100, 1)
        self.assertEqual(len(self.b.packets), 1)
        packet = self.b.packets.pop()[1]
        last = Relay()
        rerouted = json.loads(packet)
        rerouted[2:4] = [3, 4]
        for raw in (packet, packet, pages.wire(rerouted)):
            last.receive(self.c, "b", raw, 101, 2)
        self.assertEqual(len(self.c.lines), 1)
        with self.assertRaises(ValueError):
            Relay().receive(self.c, "b", self.packet, 101, 2)  # wrong first hop
        with self.assertRaises(ValueError):
            Relay().receive(self.c, "b", packet, 160, 2)
        with self.assertRaises(ValueError):
            Relay().receive(self.c, "b", packet.replace("Who", "Eve"), 100, 3)
        for hops, credit in ((0, 1), (True, 1), (1, -1), (HOPS+1, 0), (2, 47), (2, 1.2)):
            fields = json.loads(packet)
            fields[2:4] = [hops, credit]
            with self.assertRaises(ValueError):
                Relay().receive(self.c, "b", pages.wire(fields), 100, 2)
        self.assertEqual(len(self.c.lines), 1)

    def test_direct_triangle_and_unnegotiated_peer(self):
        self.c.peers.add("a")
        Relay().receive(self.b, "a", self.packet, 100, 1)
        Relay().receive(self.c, "b", self.b.packets.pop()[1], 101, 2)
        self.assertEqual(self.c.lines[0][1:], (post_id("a", self.question), self.question))
        self.b.capable.remove("c")
        Relay().receive(self.b, "a", self.packet, 100, 1)
        self.assertEqual(self.b.packets, [])

    def test_no_downgrade_or_rewrapping_old_listings(self):
        for wider in (True, False):
            legacy = pages.listing(self.site, 100, wider=wider)
            frame = pages.wire(["global1", "mesh2", 1, 20, ["list", *json.loads(legacy)]])
            with self.assertRaises(ValueError):
                Relay().receive(self.b, "a", frame, 110, 1)
        self.site.pop("mesh")
        with self.assertRaises(ValueError):
            Relay().advertise(self.a, self.site, 100, 1)
        self.site["listed"] = False
        self.site["mesh"] = True
        with self.assertRaises(ValueError):
            Relay().advertise(self.a, self.site, 100, 1)
        for body in (self.site["token"], "A" * 29, "x\ny", "☐" * 161):
            with self.assertRaises(ValueError):
                Relay().publish(self.a, "a", body, 100, 1)
        self.assertFalse(self.a.packets)

    def test_hash_routing_returns_replies_and_never_overspends(self):
        for total in range(max(LIMITS.values())+1):
            choices = branches(set("abcdefgh"), b"id", total, ("d", "g"))
            self.assertLessEqual(len(choices), 2)
            self.assertEqual(sum(n + 1 for _, n in choices), total)
            if total:
                self.assertEqual(choices[0][0], "d")
        mid = Relay()
        self.b.capable.update("defghi")
        mid.receive(self.b, "a", self.packet, 100, 1)
        child = self.b.packets[0][0]
        root = post_id("a", self.question)
        answer = line("here", "C", root)
        Relay().publish(self.c, child, answer, 101, 2)
        self.b.packets.clear()
        mid.receive(self.b, child, self.c.packets.pop()[1], 102, 3)
        self.assertEqual(self.b.packets[0][0], "a")
        self.assertNotIn(child, [p for p, _ in self.b.packets])

    def test_find_replaces_local_costs_and_accepts_older_peer_lists(self):
        server, client = socket.socketpair()
        self.addCleanup(server.close)
        self.addCleanup(client.close)
        with patch("hub.socket.socket"):
            stream = Stream("", "FIND")
        stream.sock = client
        server.sendall(b"PEERS\ta:2 b:1 c:0 d:2\ta:183 b:0 c:15 d:bad other:44\n")
        self.assertEqual(list(stream.lines()), [])
        self.assertEqual(stream.relays, {"a", "d"})
        self.assertEqual(stream.link_costs, {"a": .183, "b": float("inf")})
        self.assertFalse(stream.web_busy)
        server.sendall(b"PEERS\tb:1 d:2\t\treduced\n")
        self.assertEqual(list(stream.lines()), [])
        self.assertTrue(stream.web_busy)
        self.assertFalse(stream.link_costs)
        server.sendall(b"PEERS\tb:1 d:2\tb:122 d:42\n")
        self.assertEqual(list(stream.lines()), [])
        self.assertFalse(stream.web_busy)
        self.assertEqual(stream.link_costs, {"b": .122, "d": .042})
        server.sendall(b"PEERS\tb:1 d:2\tb:75\treduced\n")
        self.assertEqual(list(stream.lines()), [])
        self.assertTrue(stream.web_busy)
        self.assertEqual(stream.link_costs, {"b": .075})
        server.sendall(b"PEERS\tb:1 d:2\n")
        self.assertEqual(list(stream.lines()), [])
        self.assertFalse(stream.web_busy)
        self.assertFalse(stream.link_costs)
        self.assertEqual(stream.relays, {"d"})

    def test_relay_switches_on_quality_without_spending_extra_credits(self):
        wire = Wire("fast", "other", "slow", "stuck")
        wire.link_costs = {"fast": .13, "other": .49, "slow": .94, "stuck": float("inf")}
        self.origin.publish(wire, "owner", self.question, 100, 1)
        self.assertEqual([p for p, _ in wire.packets], ["fast", "other"])
        allocated = sum(1 + json.loads(raw)[3] for _, raw in wire.packets)
        held = next(reversed(self.origin.recent.values())).spare
        self.assertGreater(held, 0)
        self.assertEqual(allocated + held, LIMITS["post"])
        wire.packets.clear()
        wire.link_costs.update(fast=float("inf"), slow=.16)
        self.origin.advertise(wire, self.site, 101, 2)
        self.assertEqual([p for p, _ in wire.packets], ["slow", "other"])
        # A reply still needs a working path back to the parent.
        self.assertEqual(branches(wire.peers, b"x", 1, ("other",), wire.link_costs), [("other", 0)])
        self.assertEqual(branches(wire.peers, b"x", 1, ("fast",), wire.link_costs), [("slow", 0)])
        wire.link_costs["fast"] = .05
        self.assertEqual(branches(wire.peers, b"x", 1, costs=wire.link_costs), [("fast", 0)])

    def test_outbox_before_first_relay_keeps_one_normal_allocation(self):
        origin, wire = Relay(), Wire()
        tag = post_id("a", self.question)
        origin.publish(wire, "a", self.question, 100, 1)
        origin.publish(wire, "a", line("Answer", "GuestA", tag), 100, 1)
        self.assertFalse(wire.packets)
        wire = Wire("bridge")
        origin.writes["post"].balance = 0
        origin.writes["post"].last = 2
        origin.tick(wire, 101, 2)
        self.assertFalse(wire.packets)
        origin.tick(wire, 102, 3)
        self.assertEqual([json.loads(raw)[3] for _, raw in wire.packets],
                         [json.loads(self.packet)[3]] * 2)
        self.assertEqual(origin.routes[tag], ("bridge",))
        for i in range(4, 20):
            wire.relays = wire.capable = {f"next{i}"}
            origin.tick(wire, 100+i, i)
        for body in (self.question, line("Answer", "GuestA", tag)):
            frames = [json.loads(raw) for _, raw in wire.packets]
            spent = sum(1 + f[3] for f in frames if f[4][1][-1] == body)
            self.assertEqual(spent, LIMITS["post"])

    def test_delayed_first_send_splits_once_and_expires_normally(self):
        origin, wire = Relay(), Wire("a", "b")
        wire.link_costs = {"a": float("inf"), "b": float("inf")}
        origin.publish(wire, "owner", self.question, 100, 1)
        self.assertFalse(wire.packets)
        wire.link_costs.clear()
        origin.tick(wire, 101, 2)
        self.assertEqual(len(wire.packets), 2)
        spent = sum(1 + json.loads(raw)[3] for _, raw in wire.packets)
        self.assertEqual(spent + next(iter(origin.recent.values())).spare, LIMITS["post"])
        late = Relay()
        late.publish(Wire(), "owner", self.question, 100, 1)
        wire.packets.clear()
        late.tick(wire, 161, 62)
        self.assertFalse(wire.packets)

    def test_replacement_bridge_gets_post_reply_and_listing_after_failure(self):
        origin, bridge, end = Relay(), Relay(), Relay()
        first = Wire("dead")
        root = post_id("a", self.question)
        answer = line("Still here", "GuestA", root)
        for body in (self.question, answer):
            origin.publish(first, "a", body, 100, 1)
        origin.advertise(first, self.site, 100, 1)
        self.assertEqual(len(first.packets), 3)
        # Drop the entire first transmission. The sender never sees an ACK.
        replacement, middle, last = Wire("b"), Wire("a", "c"), Wire("b")
        origin.tick(replacement, 102, 3)
        self.assertEqual(len(replacement.packets), 3)
        for (_, lost), (_, resent) in zip(first.packets, replacement.packets):
            self.assertEqual(json.loads(lost)[4], json.loads(resent)[4])
            bridge.receive(middle, "a", resent, 103, 4)
        self.assertEqual(len(middle.packets), 3)
        ads = [end.receive(last, "b", raw, 104, 5) for _, raw in middle.packets]
        self.assertEqual([row[2] for row in last.lines], [self.question, answer])
        self.assertEqual(ads[-1][1]["token"], self.site["token"])
        self.assertTrue(ads[-1][1]["via"])

    def test_link_receipt_and_retry_limits(self):
        self.a.packets.clear()
        middle = Relay()
        endpoint = Wire("a")
        middle.receive(endpoint, "a", self.packet, 100, 1)
        middle.tick(endpoint, 101, 2)
        ack = endpoint.packets.pop()[1]
        with self.assertRaises(ValueError):
            self.origin.confirmed(self.a, "unknown", ack)
        self.a.capable.add("other")
        self.origin.confirmed(self.a, "other", ack)
        self.assertFalse(next(iter(self.origin.recent.values())).known)
        self.a.capable.remove("other")
        self.origin.tick(self.a, 105, 6)
        self.origin.tick(self.a, 110, 11)
        self.assertEqual(len(self.a.packets), 1)
        middle.receive(endpoint, "a", self.a.packets.pop()[1], 111, 12)
        self.assertEqual(len(endpoint.lines), 1)
        self.origin.confirmed(self.a, "b", ack)
        self.origin.tick(Wire(), 112, 13)
        self.origin.tick(self.a, 113, 14)
        self.assertFalse(self.a.packets)
        self.assertEqual(next(iter(self.origin.recent.values())).known, {"b"})

    def test_repeated_churn_never_replenishes_credits_or_expiry(self):
        origin = Relay()
        wire = Wire("one", "two", "three")
        origin.publish(wire, "a", self.question, 100, 1)
        origin.advertise(wire, self.site, 100, 1)
        for n in range(2, 45):
            wire.relays = wire.capable = {f"new{n}", f"other{n}"}
            origin.tick(wire, 100+n, n)
        for kind, credits in LIMITS.items():
            frames = [json.loads(raw) for _, raw in wire.packets if json.loads(raw)[4][0] == kind]
            self.assertGreater(len(frames), 2)
            self.assertEqual(sum(1 + f[3] for f in frames), credits)
        self.assertFalse(origin.recent)
        legacy = Wire("new")
        self.origin.tick(legacy, 160, 3)
        self.assertFalse(legacy.packets)
        self.origin.tick(legacy, 400, 4)
        self.assertFalse(self.origin.recent)
        self.origin.publish(Wire(), "a", self.question, 200, 10)
        self.origin.tick(Wire("late"), 199, 310)
        self.assertFalse(self.origin.recent)

    def test_author_grant_allows_only_bounded_final_delivery(self):
        origin, middle, end = Relay(), Relay(), Relay()
        a, b, c = Wire("b"), Wire("a", "c"), Wire("b")
        a.recovery, b.recovery, c.recovery = {"b"}, {"a", "c"}, {"b"}
        middle.tick(b, 99, 1)
        # c loses its link just before a publishes to b.
        b.relays = {"a"}
        middle.tick(b, 100, 2)
        origin.publish(a, "a", self.question, 101, 3)
        frame = a.packets.pop()[1]
        self.assertEqual(len(json.loads(frame)), 6)
        middle.receive(b, "a", frame, 102, 4)
        middle.tick(b, 104, 6)
        b.packets.clear()
        # A new stranger cannot get history. c can, only after negotiating.
        b.relays = b.capable = {"c", "stranger"}
        b.recovery = {"stranger"}
        middle.tick(b, 187, 89)
        self.assertFalse(b.packets)
        b.recovery.add("c")
        middle.tick(b, 189, 91)
        self.assertEqual([p for p, _ in b.packets], ["c"])
        packet = b.packets[0][1]
        fields = json.loads(packet)
        self.assertEqual(fields[3], 0)
        self.assertEqual(fields[4:], json.loads(frame)[4:])
        for altered in (fields[:5], fields[:3]+[1]+fields[4:], fields[:5]+["bogus"]):
            with self.assertRaises(ValueError):
                Relay().receive(c, "b", pages.wire(altered), 190, 92)
        with self.assertRaises(ValueError):
            Relay().receive(c, "b", packet, 401, 303)
        end.receive(c, "b", packet, 190, 92)
        end.receive(c, "b", packet, 191, 93)
        self.assertEqual(len(c.lines), 1)
        self.assertFalse(end.recent)
        self.assertFalse(c.packets)

    def test_legacy_peer_keeps_original_post_without_grant(self):
        self.assertEqual(len(json.loads(self.packet)), 5)
        self.assertEqual(json.loads(self.packet)[4][1][1], 160)
        self.origin.tick(self.a, 100, 1)
        self.origin.tick(Wire(), 120, 21)
        self.origin.tick(self.a, 170, 71)
        self.assertFalse(self.a.packets)

    def test_capability_is_link_local_and_cleared_on_loss(self):
        hub = Hub("global", control="/dev/null")
        hub.records["global"]["web"] = False
        server, client = socket.socketpair()
        self.addCleanup(server.close)
        self.addCleanup(client.close)
        server.settimeout(1)
        with patch("hub.socket.socket"):
            hub.public = Stream("", "FIND")
        hub.public.sock = client
        server.sendall(b"PEERS\tb:2 c:1\n")
        hub.directory_tick(100)
        self.assertEqual(server.recv(1024), f"1\tb\t{RECOVERY}\n".encode())
        self.assertFalse(hub.public.recovery)
        server.sendall(f"IN\tb\t1\t{RECOVERY}\nIN\tc\t1\t{RECOVERY}\n".encode())
        hub.directory_tick(101)
        self.assertEqual(hub.public.recovery, {"b"})
        # The other end could still have missed the first greeting.
        hub.directory_tick(102)
        self.assertEqual(server.recv(1024), f"1\tb\t{RECOVERY}\n".encode())
        hub.directory_tick(103)
        server.setblocking(False)
        with self.assertRaises(BlockingIOError):
            server.recv(1024)
        server.setblocking(True)
        server.sendall(b"PEERS\tc:1\n")
        hub.directory_tick(104)
        self.assertFalse(hub.public.recovery)

    def test_withdrawing_or_replacing_listing_cancels_repairs(self):
        relay = Relay()
        relay.advertise(self.a, self.site, 101, 2)
        relay.expire_listing(self.site["token"], "Different title")
        self.assertFalse(relay.recent)
        relay.advertise(self.a, self.site, 103, 4)
        relay.expire_listing()
        self.assertFalse(relay.recent)

    def test_listing_is_retried_after_local_rate_limit(self):
        hub = Hub("global", control="/dev/null")
        hub.records["test"] = self.site
        hub.active = "test"
        hub.room = hub.public = Wire("b")
        hub.room.ready = True
        hub.public.lines = lambda: ()
        sent = []
        hub.public.post = lambda target, raw: sent.append((target, raw))
        with patch("hub.time.time", return_value=100):
            for now in (100, 101, 102):
                hub.last_ad = 0
                hub.directory_tick(now)
            self.assertTrue(hub.pending_ad)
            sent.clear()
            hub.directory_tick(111)
            self.assertFalse(hub.pending_ad)
            self.assertTrue(any(peer == "b" for peer, _ in sent))
            self.assertFalse(any(peer == "*" for peer, _ in sent))

    def test_secondary_branch_spreads_work_without_losing_best_path(self):
        costs = {"primary": .1, "a": .3, "b": .34, "slow": .9}
        seen = set()
        for i in range(32):
            first, other = branches(set(costs), bytes([i]), 7, costs=costs)
            self.assertEqual(first, ("primary", 3))
            self.assertEqual(other[1], 2)
            seen.add(other[0])
        self.assertEqual(seen, {"a", "b"})

    def test_burst_sender_quotas_bounded_state_and_recovery(self):
        for i in range(100):
            self.origin.publish(self.a, "a", str(i), 100, 1)
        self.assertEqual(len(self.a.packets), 5)
        for i in range(MAX_SEEN + 10):
            self.origin.publish(self.a, "a", str(i), 110+i, 10+i)
            self.a.packets.clear()
        self.assertEqual(len(self.origin.seen), MAX_SEEN)
        self.assertLessEqual(len(self.origin.recent), MAX_RECENT)
        self.assertEqual(len(self.origin.routes), MAX_ROUTES)
        self.b.capable.add("d")
        middle = Relay()
        for i in range(100):
            Relay().publish(self.a, "a", "🙌"*120, 120, 1)
            middle.receive(self.b, "a", self.a.packets.pop()[1], 121, 10)
        self.assertLessEqual(len(self.b.packets), 8)
        self.assertLessEqual(sum(len(r) for _, r in self.b.packets), 6144)
        self.b.packets.clear()
        listing_source = Wire("b")
        Relay().advertise(listing_source, self.site, 120, 10)
        middle.receive(self.b, "d", listing_source.packets.pop()[1], 121, 10)
        self.assertEqual(len(self.b.packets), 2)
        self.b.packets.clear()
        self.origin.publish(self.a, "a", "after pause", 3000, 3000)
        middle.receive(self.b, "a", self.a.packets.pop()[1], 3001, 3000)
        self.assertEqual(len(self.b.packets), 2)


if __name__ == "__main__":
    unittest.main()
