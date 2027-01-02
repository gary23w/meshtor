"""Offline checks for Chat's public feed and opt-in Internet discovery."""
import os
from collections import OrderedDict, deque
from pathlib import Path
import queue
import socket
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import chat
import chat_internets
from discussions import CREDENTIAL, Discussions, line, post_id
from hub import Hub
import pages
from public_mesh import PREFIX, RECEIPT
from portal import LocalServer

ME, ALICE, BOB = ("fd" + x * 30 for x in "012")


TEST_CODE = "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-Z234"


class WindowSessionTests(unittest.TestCase):
    def test_window_and_role_are_bound_to_first_successful_room(self):
        for cmd in ("NEW", "HOST " + TEST_CODE.replace("-", ""), "JOIN " + TEST_CODE.replace("-", "")):
            room = chat.PrivateSession(cmd)
            prefix = room.command().splitlines()[1]
            self.assertRegex(prefix, r"^KEEP [0-9a-f]{64}$")
            self.assertNotEqual(prefix, chat.PrivateSession(cmd).command().splitlines()[1])
            self.assertTrue(room.accept(ME, TEST_CODE))
            role = "JOIN" if cmd.startswith("JOIN ") else "HOST"
            self.assertEqual(room.command(), "ROOM\n" + prefix + "\n" + role + " " + TEST_CODE)
            self.assertFalse(room.accept(ALICE, TEST_CODE))
            self.assertFalse(room.accept(ME, TEST_CODE.replace("A", "Z")))
            room.close()
            self.assertFalse(room.address or room.invite or room.initial or any(room.secret))

    def test_wrong_invitation_cannot_replace_the_intended_room(self):
        room = chat.PrivateSession("JOIN " + TEST_CODE)
        self.assertFalse(room.accept(ME, TEST_CODE.replace("A", "Z")))
        self.assertFalse(room.accept(ME, ""))
        self.assertFalse(room.address)


class Topics(unittest.TestCase):
    def test_peers_agree_on_parents_and_only_render_the_claimed_name(self):
        a, b = Discussions(), Discussions()
        wire = line("Can you see the greenhouse?", "ivy")
        key = a.receive(ALICE, wire, mine=True).topic
        original = b.receive(ALICE, wire)
        self.assertEqual(original.topic, key)
        self.assertEqual(original.peer, ALICE)
        self.assertIn(ALICE[2:12], original.author)
        other = a.receive(BOB, wire)
        self.assertNotEqual(key, other.topic)
        reply = line("Yes, nice tomatoes", "ivy", key)
        a.receive(BOB, reply)
        b.receive(BOB, reply, mine=True)
        self.assertEqual(a.ranked("TOMATOES ivy")[0][0], key)
        self.assertEqual(a.ranked(newest=True)[0][0], other.topic)
        self.assertEqual(a.topics[key].latest.body, b.topics[key].latest.body)
        self.assertEqual(a.topics[key].latest.peer, BOB)

    def test_partial_mesh_and_bounded_history(self):
        board = Discussions()
        for n in range(300):
            board.receive(str(n), line(str(n), "reader"))
        self.assertEqual(len(board.topics), 120)
        self.assertEqual(len(board.names), 256)
        for i in range(70):
            board.receive(ALICE, line(str(i), "ivy", "a"*16))
        topic = board.topics["a"*16]
        self.assertEqual(topic.first.author, "MeshTor")
        self.assertEqual(len(topic.replies), 49)
        self.assertEqual(topic.latest.body, "69")

    def test_credentials_are_recognized_even_in_a_sentence(self):
        token = pages.create("Home", "amber", False, False, "")["token"]
        for value in [token, "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-Z234", "abcdef" + "z"*23]:
            self.assertRegex("try " + value + " here", CREDENTIAL)
        self.assertNotRegex(f"Internet [{ALICE}] Book club", CREDENTIAL)
        self.assertIsNone(chat_internets.invitation("mt1.t" + "="*64))


class Recovery(unittest.TestCase):
    def setUp(self):
        c = self.chat = chat.Chat.__new__(chat.Chat)
        c.me, c.private, c.queue_public = ME, False, True
        c.current, c.page, c.topic = chat.ALL, "chat", ""
        c.discussions = Discussions()
        c.recent_public = OrderedDict()
        c.outbox, c.pending, c.peers = deque(), {}, {}
        c.flushing, c.seq = False, 0
        c.link = SimpleNamespace(outgoing=queue.Queue())
        c.draw = c.schedule_people = lambda: None
        c.append = c.status = lambda *args: None
        self.callbacks = []
        c.root = SimpleNamespace(after=lambda ms, callback: self.callbacks.append(callback))

    def test_coalesce_both_arrival_orders_and_deliver_distinct_repeats(self):
        c = self.chat
        body = line("Hello", "Alice")
        key = post_id(ALICE, body)
        for relay in ("", key, key, ""):
            c.accept(chat.ALL, BOB if relay else ALICE, body, relay_id=relay)
        self.assertEqual(c.discussions.serial, 2)
        c.accept(chat.ALL, ALICE, body)
        self.assertEqual(c.discussions.serial, 3)

    def test_queued_reply_survives_failed_send_and_preserves_parent(self):
        c = self.chat
        parent = post_id(ALICE, "First")
        reply = line("Back", "Gary", parent)
        self.assertTrue(c.queue_line(reply, "Back", parent))
        self.assertFalse(self.callbacks)
        c.handle(("PEERS", ALICE + ":1"))
        self.callbacks.pop()()
        c.receipt("1", "0", "0")
        self.assertEqual(len(c.outbox), 1)
        self.callbacks.pop()()
        self.assertEqual(c.pending["2"], (chat.ALL, "Back", parent, reply))
        c.receipt("2", "1", "1")
        self.assertFalse(c.outbox)
        self.assertEqual(c.discussions.topics[parent].latest.body, "Back")

    def test_no_private_codes_or_silent_queue_eviction(self):
        c = self.chat
        self.assertFalse(c.queue_line("z"*29, "code", ""))
        c.queue_public = False
        self.assertFalse(c.queue_line("private", "private", ""))
        c.queue_public = True
        for i in range(64):
            self.assertTrue(c.queue_line(str(i), str(i), ""))
        self.assertFalse(c.queue_line("overflow", "overflow", ""))
        self.assertEqual(c.outbox[0][0], "0")


class Discovery(unittest.TestCase):
    def node(self, mode="global"):
        h = Hub(mode, "/missing-chat-test-socket")
        self.addCleanup(h.close)
        packets = []
        h.public = SimpleNamespace(peers={"one", "two"}, post=lambda dest, raw: packets.append((dest, raw)),
                                   close=lambda: None)
        h.room = SimpleNamespace(ready=True, close=lambda: None)
        return h, packets

    def host(self):
        h, packets = self.node()
        record = pages.create("Ivy", "amber", True, False, "")
        h.active = pages.details(record["token"])["id"]
        h.records[h.active] = record
        return h, packets

    def server(self, h):
        server = LocalServer(h, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_automatic_mesh_listing_without_a_chat_window(self):
        owner, outbound = self.host()
        middle, forwarded = self.node()
        last, local = self.node()
        for h in (owner, middle, last):
            h.records["global"]["web"] = False
            h.public.relays = set(h.public.peers)
            h.public.lines = lambda: iter(())
        owner.public.relays = {"one"}
        owner.directory_tick(200)
        self.assertEqual([who for who, _ in outbound], ["*", "one"])
        middle.public.lines = lambda: iter([("one", "1", outbound[-1][1])])
        middle.directory_tick(201)
        self.assertEqual([who for who, raw in forwarded if raw.startswith(RECEIPT)], ["one"])
        frames = [(who, raw) for who, raw in forwarded if raw.startswith(PREFIX)]
        self.assertEqual([who for who, _ in frames], ["two"])
        last.public.lines = lambda: iter([("one", "1", frames[0][1])])
        last.directory_tick(202)
        self.assertEqual(last.chat_directory()["directory"][0]["id"], owner.active)
        self.assertTrue(last.chat_directory()["directory"][0]["via"])
        self.assertNotIn("token", last.chat_directory()["directory"][0])
        last.directory_tick(203)
        self.assertEqual([who for who, raw in local if raw.startswith(PREFIX)], ["two"])
        self.assertTrue(all(raw.startswith((PREFIX, RECEIPT)) for _, raw in local))
        owner.record["listed"] = False
        owner.directory_tick(230)
        self.assertEqual(len(outbound), 2)

    def test_saved_listing_requires_consent_to_widen(self):
        owner, outbound = self.host()
        owner.record.pop("mesh")
        owner.public.relays = {"one"}
        owner.public.lines = lambda: iter(())
        edit = dict(action="edit", generation=owner.generation, listed=True, color="mint",
                    intro="Still local", title="Ivy")
        owner.change(edit)
        owner.directory_tick(200)
        self.assertEqual([who for who, _ in outbound], ["*"])
        owner.change(dict(edit, mesh=True))
        owner.directory_tick(230)
        self.assertEqual([who for who, _ in outbound], ["*", "*", "one"])

    def test_owner_opt_in_one_extra_link_then_expiry(self):
        owner, outbound = self.host()
        middle, forwarded = self.node()
        last, further = self.node()
        now = time.time()
        ordinary = pages.listing(owner.record, now)
        middle.receive_listing(ordinary, now, 100)
        self.assertEqual(forwarded, [])
        with self.assertRaises(pages.Problem):
            middle.receive_listing("share1 " + ordinary, now, 100)
        data = dict(action="share-listing", id=owner.active, generation=owner.generation)
        owner.change(data)
        with self.assertRaises(pages.Problem):
            owner.change(data)
        self.assertEqual(len(outbound), 1)
        self.assertLessEqual(len(outbound[0][1].encode()), 480)
        for t in (100, 110):
            middle.receive_listing(outbound[0][1], now, t)
        self.assertEqual(len(forwarded), 1)
        self.assertTrue(forwarded[0][1].startswith("via1 "))
        last.receive_listing(forwarded[0][1], now, 120)
        self.assertEqual(further, [])
        self.assertTrue(last.chat_directory()["directory"][0]["via"])
        with self.assertRaises(pages.Problem):
            last.receive_listing(forwarded[0][1].replace("Ivy", "Eve"), now, 121)
        with self.assertRaises(pages.Problem):
            last.receive_listing(forwarded[0][1], now + 91, 200)
        last.change(dict(action="join", id=owner.active, generation=last.generation))
        self.assertEqual(last.record["secret"], owner.record["secret"])

    def test_no_private_or_stale_listing_and_no_keys_in_local_feed(self):
        owner, packets = self.host()
        private = owner.record
        private["listed"] = False
        port = self.server(owner)
        state = chat_internets.request("chat-directory", port)
        for field in ("owner", "secret", "token"):
            self.assertNotIn(private[field], pages.wire(state))
        self.assertNotIn("doc", state)
        with self.assertRaises(pages.Problem):
            chat_internets.request("share-listing", port, id=owner.active, generation=owner.generation)
        self.assertEqual(packets, [])
        token = chat_internets.request("invite", port, generation=state["generation"])["token"]
        self.assertEqual(token, private["token"])
        owner.switch("global")
        with self.assertRaises(pages.Problem):
            chat_internets.request("invite", port, generation=state["generation"])
        for mode in ("private", "offline"):
            owner.mode = mode
            with self.assertRaises(pages.Problem):
                chat_internets.request("chat-directory", port)

    def test_real_local_passphrase_join_checks_before_switch(self):
        h, _ = self.node()
        port = self.server(h)
        password = "isolated test only"
        token = pages.create("Radio", "sky", False, False, password)["token"]
        self.assertTrue(chat_internets.invitation(token)["locked"])
        with self.assertRaises(pages.Problem):
            chat_internets.request("join", port, token=token, generation=h.generation, password="wrong passphrase")
        self.assertEqual(h.active, "global")
        chat_internets.request("join", port, token=token, generation=h.generation, password=password)
        self.assertEqual(h.active, pages.details(token)["id"])
        self.assertFalse(h.saved)


class FakeLink:
    def __init__(self, command, notify):
        self.lines, self.outgoing = queue.Queue(), queue.Queue()
        self.command = command


@unittest.skipUnless(os.environ.get("MESHTOR_TEST_DISPLAY") and
                     os.environ.get("MESHTOR_TEST_DISPLAY") == os.environ.get("DISPLAY"),
                     "Use a separate test display")
class Interface(unittest.TestCase):
    def setUp(self):
        self.root = root = chat.tk.Tk()
        self.addCleanup(self.close)
        self.errors = []
        root.report_callback_exception = lambda *args: self.errors.append(args)
        original = chat.tk.PhotoImage

        def icon(*args, **kw):
            if kw.pop("file", None):
                kw.update(width=128, height=128)
            return original(*args, **kw)

        patcher = patch.object(chat.tk, "PhotoImage", icon)
        patcher.start()
        self.addCleanup(patcher.stop)

    def close(self):
        for token in self.root.tk.call("after", "info"):
            self.root.after_cancel(token)
        self.root.destroy()
        self.assertFalse(self.errors)

    def client(self, private=None):
        with patch.object(chat, "Link", FakeLink):
            app = chat.Chat(self.root, private)
        app.handle(["READY", ME, TEST_CODE if private else ""])
        app.handle(["PEERS", ALICE + ":1 " + BOB + ":1"])
        self.root.update()
        return app

    def until(self, condition):
        end = time.monotonic() + 3
        while not condition() and time.monotonic() < end:
            self.root.update()
            time.sleep(.002)
        self.assertTrue(condition())

    def test_live_local_socket_wakes_tk_and_releases_writer(self):
        with tempfile.TemporaryDirectory() as home, socket.socket(socket.AF_UNIX) as service:
            path = str(Path(home) / "control")
            service.settimeout(3)
            service.bind(path)
            service.listen()
            with patch.object(chat, "CONTROL", path):
                c = chat.Chat(self.root)
                conn, _ = service.accept()
            with conn:
                conn.settimeout(3)
                self.assertEqual(conn.recv(32), b"DESK\n")
                conn.sendall(f"READY\t{ME}\t\nPEERS\t{ALICE}:1\n".encode())
                self.until(lambda: c.peers.get(ALICE))
                c.compose.insert(0, "test")
                c.send_text()
                self.assertEqual(conn.recv(64), b"1\t*\ttest\n")
                conn.sendall(b"TX\t1\t1\t1\n" + (f"IN\t{ALICE}\t0\tquestion\n"*80).encode())
                self.until(lambda: len(c.logs.get("*", ())) == 81)
                self.assertEqual(c.logs["*"][0].author, "You")
            self.until(lambda: not c.me and c.link.closed.is_set())
            self.assertFalse(c.pending)

    def test_keyboard_navigation_including_alt_numbers_and_quick_filter(self):
        c = self.client()
        c.handle(["IN", ALICE, "0", "seed swap"])
        c.handle(["IN", BOB, "0", "night radio"])
        with patch.object(c.internets, "refresh"):
            c.compose.focus_force()
            self.root.update()
            def press(key):
                self.root.focus_get().event_generate("<" + key + ">")
                self.root.update()
            press("Alt-KeyPress-2")
            self.assertEqual(c.page, "threads")
            c.feed.query.set("seed")
            press("Return")
            self.assertEqual(c.page, "thread")
            self.assertEqual(c.visible[0].body, "seed swap")
            c.select(ALICE)
            press("Escape")
            self.assertEqual(c.page, "thread")
            press("Alt-KeyPress-3")
            self.assertEqual(c.page, "internets")
            press("Alt-KeyPress-1")
            self.assertEqual(c.page, "chat")
            press("Control-f")
            self.assertEqual(c.page, "threads")
            self.assertEqual(self.root.focus_get(), c.feed.search)

    def test_drafts_shortcuts_search_and_unread(self):
        c = self.client()
        c.handle(["IN", ALICE, "0", line("Hello", "Ivy")])
        c.compose.insert(0, "public draft")
        c.compose.icursor(2)
        c.compose.focus_force()
        self.root.update()
        c.compose.event_generate("<Control-k>")
        self.root.update()
        self.assertEqual(c.compose.get(), "public draft")
        c.filter.set("ivY")
        self.root.update()
        self.assertEqual(c.peer_ids, [ALICE])
        c.find.event_generate("<Return>")
        self.assertEqual(c.current, ALICE)
        c.compose.insert(0, "private draft")
        c.handle(["IN", BOB, "1", "hi"])
        c.handle(["IN", BOB, "1", "hello"])
        self.assertEqual(c.unread[BOB], 2)
        c.select("*")
        self.assertEqual(c.compose.get(), "public draft")
        c.select(ALICE)
        self.assertEqual(c.compose.get(), "private draft")
        c.handle(["PEERS", BOB + ":1"])
        c.send_text()
        self.assertTrue(c.link.outgoing.empty())
        self.assertEqual(c.compose.get(), "private draft")
        c.select(BOB)
        self.assertNotIn(BOB, c.unread)

    def test_late_parent_fills_in_an_open_thread(self):
        c = self.client()
        key = "abcd" * 4
        c.handle(["IN", BOB, "2:" + "1"*16, line("First reply", "Fern", key)])
        c.open_thread(key)
        c.handle(["IN", ALICE, "2:" + key, line("Question", "River")])
        self.assertEqual([m.body for m in c.visible], ["Question", "First reply"])

    def test_relay_is_replyable_but_never_a_contact(self):
        c = self.client()
        key = "abcd" * 4
        c.handle(["IN", BOB, "2:" + key, line("New thread", "Fern")])
        first = c.discussions.topics[key].first
        self.assertTrue(first.relayed)
        self.assertIn("via mesh", first.author)
        self.assertFalse(first.peer)
        self.assertNotIn(BOB, c.discussions.names)
        c.open_thread(key)
        c.compose.insert(0, "I see it")
        c.send_text()
        self.assertIn(("Re [" + key + "] I see it").encode(), c.link.outgoing.get_nowait())

    def test_reply_routing_mention_and_prevent_broadcasting_credentials(self):
        c = self.client()
        c.handle(["IN", ALICE, "0", "question"])
        c.browse("threads")
        c.feed.open()
        self.assertEqual(c.page, "thread")
        key = c.topic
        c.name = "lemur"
        c.compose.insert(0, "answer")
        c.send_text()
        self.assertEqual(c.link.outgoing.get_nowait().decode(), f"1\t*\t@lemur · Re [{key}] answer\n")
        c.name = ""
        c.handle(["TX", "1", "1", "1"])
        self.assertEqual(c.discussions.topics[key].latest.body, "answer")
        self.assertEqual(c.visible[-1].author, "You")
        record = pages.create("Park", "sky", True, False, "")
        token = record["token"]
        c.select("*")
        c.compose.insert(0, token)
        c.send_text()
        self.assertTrue(c.link.outgoing.empty())
        c.compose.delete(0, "end")
        c.handle(["IN", ALICE, "1", token])
        c.select(ALICE)
        self.assertNotIn(token, c.text.get("1.0", "end"))
        self.assertIn("Review invite", c.text.get("1.0", "end"))
        identity = pages.details(token)["id"]
        c.internets.snapshot = dict(active=identity, listed=True, directory=[])
        c.mention(identity)
        self.assertIn(identity, c.compose.get())
        self.assertNotIn(token, c.compose.get())

    def test_direct_invite_is_confirmed_and_bound_to_exact_peer(self):
        c = self.client()
        token = pages.create("Library", "mint", False, False, "")["token"]
        key = pages.details(token)["id"]
        state = dict(active=key, generation="old", records=[dict(id=key, owner=True, name="Library")])
        c.select(ALICE)

        def respond(action, done, **kwargs):
            if action == "chat-directory":
                done(state)
            else:
                self.assertEqual((action, kwargs), ("invite", dict(generation="old")))
                self.send = done

        with patch.object(c.internets, "run", respond), patch("chat_internets.messagebox.askyesno") as ask:
            ask.return_value = False
            c.internets.share()
            self.assertTrue(c.link.outgoing.empty())
            ask.return_value = True
            c.internets.share()
            c.select(BOB)
            self.send(dict(token=token))
            self.assertTrue(c.link.outgoing.empty())
            c.select(ALICE)
            c.internets.share()
            self.send(dict(token=token))
            self.assertEqual(c.link.outgoing.get_nowait().decode(), f"1\t{ALICE}\t{token}\n")
            c.handle(["TX", "1", "0", "0"])
            self.assertNotIn(token, c.compose.get() + c.text.get("1.0", "end"))

    def test_private_recovery_retries_through_service_startup_and_keeps_its_identity(self):
        c = self.client("NEW")
        prefix = c.link.command.splitlines()[1]
        with patch.object(chat, "Link", FakeLink):
            for _ in range(2):
                c.handle(["END"])
                self.assertFalse(c.me or c.peers)
                self.assertTrue(c.retry_job)
                self.root.after_cancel(c.retry_job)
                c.retry()
                self.assertEqual(c.link.command, "ROOM\n" + prefix + "\nHOST " + TEST_CODE)
            c.handle(["READY", ME, TEST_CODE])
            c.handle(["PEERS", ALICE + ":1"])
            self.assertIn(ALICE, c.peers)
            self.assertEqual(c.invite, TEST_CODE)
            c.handle(["END"])
            self.root.after_cancel(c.retry_job)
            c.retry()
            c.handle(["READY", BOB, TEST_CODE])
            c.handle(["PEERS", ALICE + ":1"])
            self.assertTrue(c.failed)
            self.assertFalse(c.peers or c.me)
            c.handle(["END"])
            self.assertIsNone(c.retry_job)

    def test_invalid_room_never_retries_or_joins_public(self):
        with patch.object(chat, "Link", FakeLink):
            c = chat.Chat(self.root, "JOIN " + TEST_CODE)
            c.handle(["INVALID"])
            c.handle(["END"])
            self.assertIsNone(c.retry_job)
            self.assertFalse(c.me or c.peers)

    def test_only_a_previously_connected_joiner_requests_recovery(self):
        with patch.object(chat, "Link", FakeLink):
            c = self.client("JOIN " + TEST_CODE)
            self.assertTrue(c.link.command.endswith("\nJOIN " + TEST_CODE))
            c.handle(["PEERS", ""])
            c.handle(["END"])
            self.root.after_cancel(c.retry_job)
            c.retry()
            self.assertTrue(c.link.command.endswith("\nREJOIN " + TEST_CODE))
            c.handle(["READY", ME, TEST_CODE])
            self.assertEqual(c.me, ME)
            self.assertFalse(c.session.host)

    def test_private_room_remains_separate(self):
        c = self.client("NEW")
        self.assertFalse(hasattr(c, "internets"))
        self.assertRegex(c.link.command, r"^ROOM\nKEEP [0-9a-f]{64}\nNEW$")
        c.compose.insert(0, "friends")
        c.send_text()
        self.assertEqual(c.link.outgoing.get_nowait(), b'1\t*\t{"t": "text", "body": "friends"}\n')
        c.handle(["IN", ALICE, "0", '{"t":"text","body":"hi"}'])
        self.assertEqual(c.visible[-1].body, "hi")
        self.assertFalse(c.discussions.topics)

    def test_listing_join_requires_review_and_never_launches_with_secrets(self):
        c = self.client()
        hub = Hub("global", "/missing-chat-test-socket")
        self.addCleanup(hub.close)
        record = pages.create("Seed swap", "mint", True, False, "")
        hub.receive_listing(pages.listing(record, time.time()), time.time(), 0)
        server = LocalServer(hub, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        local = chat_internets.request

        def controls(widget):
            for child in widget.winfo_children():
                yield child
                yield from controls(child)

        def click(text):
            for item in controls(self.root):
                if isinstance(item, chat.tk.Button) and item.cget("text") == text:
                    item.invoke()
                    return
            self.fail(f"Missing {text}")

        with patch.object(chat_internets, "request", lambda action, **kw: local(action, server.server_port, **kw)), \
                patch.object(chat_internets, "launch") as launch:
            c.browse("internets")
            self.until(lambda: bool(c.feed.rows))
            c.feed.open()
            self.until(lambda: not c.internets.busy)
            click("Cancel")
            self.assertEqual(hub.active, "global")
            self.assertFalse(launch.called)
            c.feed.open()
            self.until(lambda: not c.internets.busy)
            click("Join and open")
            self.until(lambda: launch.called and not c.internets.loading)
            launch.assert_called_once_with("web")
            self.assertEqual(hub.active, pages.details(record["token"])["id"])

    def test_thread_and_author_clicks_and_full_history(self):
        c = self.client()
        c.handle(["IN", ALICE, "0", "Can anyone see this?"])
        key = c.visible[0].topic

        def click_tag(tag):
            self.root.update()
            x, y, w, h = c.text.bbox(c.text.tag_ranges(tag)[0])
            for event in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                c.text.event_generate(event, x=x+w//2, y=y+h//2)
                self.root.update()

        click_tag("reply")
        self.assertEqual(c.page, "thread")
        for i in range(80):
            c.handle(["IN", BOB, "0", line(f"Reply {i}", topic=key)])
        self.assertEqual(len(c.visible), 50)
        self.assertEqual(c.text.get("2.0", "2.end"), "Can anyone see this?")
        self.assertEqual(c.text.get("5.0", "5.end"), "Reply 31")
        c.text.yview_moveto(0)
        click_tag("peer")
        self.assertEqual(c.current, ALICE)
        c.compose.insert(0, "direct")
        c.send_text()
        c.handle(["END"])
        self.assertEqual(c.compose.get(), "direct")
        self.assertEqual(c.sendbtn.cget("state"), "disabled")
