"""Portable local builds, voluntary adoption and per-user private startup."""
import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "rootfs/usr/local/lib/meshtor"), str(ROOT / "tools")]
import appearance
import build_stack
import desktop_print
from destinations import AHMIA
from hub import Hub
import pages
from portal import LocalServer
import private_start
import stack_sync
import stacks
import studio


def change(hub, action, **fields):
    return hub.change(dict(action=action, generation=hub.generation, **fields))


class Stacks(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(appearance, "path", return_value=self.home / "appearance"))
        self.built = self.home / "built.json"
        self.enterContext(patch.object(stacks, "BUNDLED", self.built))
        self.pack = build_stack.compile_design(ROOT / "profiles/harbour")
        self.key = stacks.identifier(self.pack)
        self.now = time.monotonic()

    def node(self, mode="private"):
        hub = Hub(mode, "/nonexistent")
        self.addCleanup(hub.close)
        return hub

    def visitor(self, boot=True, auto=True):
        host = pages.create("Harbour", "mint", False, False, "")
        host["doc"]["pages"][stacks.PAGE] = stacks.descriptor(self.key)
        h = self.node()
        change(h, "private-start" if boot else "join", token=host["token"], useDesign=auto)
        h.room = Mock()
        self.front(h, host)
        return h, host

    def front(self, h, host):
        nonce = "c" * 32
        h.challenges["peer"] = nonce
        h.receive("peer", pages.signed(host, "front-v1", [nonce, host["doc"]]), self.now)

    def deliver(self, h, pack=None):
        h.receive("peer", stack_sync.DATA + pages.wire(pack or self.pack), self.now+1)

    def test_personal_looks_and_stamp_books_stay_separate(self):
        old = studio.save(studio.read(), dict(target="chat", code="print1-000110-aa381b"))
        stacks.save_download(self.key, self.pack)
        self.assertEqual(studio.read(), old)
        stacks.select(self.key)
        self.assertEqual(desktop_print.active(), self.pack["desktop"])
        self.assertEqual(studio.Look("chat").code, self.pack["looks"]["chat"])
        book = studio.save(studio.read(), dict(target="album", collect=True, pin=""))
        book = studio.save(book, dict(target="chat", code=self.pack["looks"]["chat"]))
        self.assertEqual(book["earned"], ["chat"])
        book = studio.save(book, dict(target="album", collect=True, pin="chat"))
        self.assertEqual(studio.Look("chat").pin, "⚓")
        desktop_print.save(None)
        self.assertIsNone(desktop_print.active())
        stacks.select("")
        self.assertEqual(studio.read(), old)
        stacks.select(self.key)
        self.assertEqual(studio.read(), book)
        self.assertIsNone(desktop_print.active())

    def test_built_default_and_high_contrast(self):
        self.built.write_bytes(stacks.encode([self.pack]))
        self.assertEqual(stacks.selection()[0], self.key)
        with patch.object(appearance, "access", return_value=(False, True)):
            self.assertIsNone(desktop_print.active())
            self.assertIsNone(studio.Look("chat").code)
        stacks.select("")
        self.assertFalse(stacks.active())

    def test_data_only(self):
        for field, value in [("lua", "do()"), ("packages", ["git"]), ("renderer", "d3d12"),
                             ("version", True), ("plugins", {"cmd": "go"}),
                             ("plugins", {"stamps": {"set": ["A","B","C",3,100]}}),
                             ("desktop", dict(self.pack["desktop"], pins=["shell /"])),
                             ("front", dict(self.pack["front"], banner="file:/")),
                             ("looks", {"web": "script"}), ("name", "\u202eexample")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                stacks.validate(dict(self.pack, **{field: value}))
        with self.assertRaises(ValueError):
            build_stack.compile_design(ROOT / "profiles/generator")
        with self.assertRaises(ValueError):
            build_stack.asset(self.home, {"asset": "../x.art"}, 8, 8, False)

    def test_limit_and_removal(self):
        for i in range(stacks.CAPACITY):
            p = dict(self.pack, name=str(i))
            stacks.save_download(stacks.identifier(p), p)
        with self.assertRaises(ValueError):
            stacks.save_download(self.key, self.pack)
        key = next(iter(stacks.catalog()[1]))
        stacks.select(key)
        with self.assertRaises(ValueError):
            stacks.forget(key)
        stacks.select("")
        stacks.forget(key)
        stacks.save_download(self.key, self.pack)
        self.assertEqual(len(stacks.catalog()[1]), stacks.CAPACITY)

    def test_normal_join_fetches_once_without_switching(self):
        h, host = self.visitor(boot=False)
        h.room.post.assert_called_once_with("peer", stack_sync.GET + self.key)
        self.deliver(h)
        self.assertFalse(stacks.active())
        self.assertIn(self.key, stacks.catalog()[1])
        self.front(h, host)
        h.room.post.assert_called_once()
        self.assertNotIn(self.key, pages.wire(h.chat_directory()))

    def test_private_start_adopts_once_and_never_follows_replacement(self):
        h, host = self.visitor()
        self.deliver(h)
        self.assertEqual(stacks.selection()[0], self.key)
        newer = dict(self.pack, name="Different")
        host["doc"]["version"] += 1
        host["doc"]["pages"][stacks.PAGE] = stacks.descriptor(stacks.identifier(newer))
        self.front(h, host)
        self.deliver(h, newer)
        self.assertEqual(stacks.selection()[0], self.key)
        self.assertEqual(len(stacks.catalog()[1]), 2)

    def test_private_start_respects_later_manual_choice_and_opt_out(self):
        h, _ = self.visitor()
        stacks.select("")
        self.deliver(h)
        self.assertFalse(stacks.active())
        self.visitor(auto=False)
        self.assertFalse(stacks.active())
        self.visitor()
        self.assertEqual(stacks.selection()[0], self.key)

    def test_only_response_to_verified_current_peer_accepted(self):
        h, host = self.visitor()
        h.receive("stranger", stack_sync.DATA + pages.wire(self.pack), self.now)
        self.assertFalse(stacks.catalog()[1])
        self.deliver(h, dict(self.pack, name="Replaced"))
        self.assertFalse(stacks.catalog()[1])
        h, host = self.visitor()
        change(h, "switch", id="global")
        self.deliver(h)
        self.assertFalse(stacks.catalog()[1])
        self.assertFalse(stacks.active())

    def test_host_opt_in_rate_limit_collision_and_removal(self):
        h = self.node()
        self.built.write_bytes(stacks.encode([self.pack]))
        change(h, "create", color="sky", title="Ships", design=self.key)
        self.assertNotIn(stacks.PAGE, pages.GLOBAL["pages"])
        other = pages.create("Empty", "mint", False, False, "")
        self.assertFalse(other["doc"]["pages"])
        h.room = Mock()
        h.receive("visitor", pages.wire(["get", "a"*32]), self.now)
        h.room.post.reset_mock()
        for delta in (0, 1):
            h.receive("visitor", stack_sync.GET+self.key, self.now+delta)
        h.room.post.assert_called_once_with("visitor", stack_sync.DATA+pages.wire(self.pack))
        version = h.record["doc"]["version"]
        change(h, "share-stack", version=version, design="")
        self.assertFalse(stacks.offered(h.record["doc"]))
        change(h, "put", name=stacks.PAGE, label="Existing", body="mine")
        with self.assertRaises(pages.Problem):
            change(h, "share-stack", version=h.record["doc"]["version"], design=self.key)
        self.assertEqual(h.record["doc"]["pages"][stacks.PAGE]["body"], "mine")

    def test_private_start_only_from_private_base(self):
        for mode in ("global", "offline"):
            with self.assertRaises(pages.Problem):
                change(self.node(mode), "private-start", token="")
        h, _ = self.visitor()
        with self.assertRaises(pages.Problem):
            change(h, "private-start", token="")

    def test_onion_uses_only_private_route_and_never_passes_destination_in_argv(self):
        invitation = pages.create("Water", "mint", False, False, "")["token"]
        gate = {"web": True, "generation": "a"*24}
        owner = Mock()
        with patch.object(private_start, "site_route", return_value=(owner,"socks5://127.0.0.1:5972")) as site, \
             patch.object(subprocess, "run") as run:
            for value in ("example.org", "invalid.onion", "https://example.com", AHMIA[1] + "/redirect"):
                with self.assertRaises(ValueError):
                    private_start.onion_invite(value, gate)
            site.assert_not_called()
            run.return_value = subprocess.CompletedProcess([], 0, (invitation+"\n200").encode())
            self.assertEqual(private_start.onion_invite(AHMIA[1], gate), invitation)
            args = run.call_args.args[0]
            self.assertIn("socks5h://127.0.0.1:5972", args)
            self.assertNotIn(AHMIA[1], str(args))
            self.assertIn(b"/.well-known/meshtor", run.call_args.kwargs["input"])
            owner.close.assert_called_once()
            run.return_value.stdout = (invitation+"\n302").encode()
            with self.assertRaises(ValueError):
                private_start.onion_invite(AHMIA[1], gate)

    def test_portal_and_native_settings_follow_each_other(self):
        h = self.node()
        stacks.save_download(self.key, self.pack)
        server = self.enterContext(LocalServer(h, 0))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        def request(action, **args):
            conn = http.client.HTTPConnection(server.host, timeout=3)
            body = dict(action=action, generation=h.generation, **args)
            conn.request("POST", "/api", json.dumps(body), {"Origin":"http://"+server.host,
                         "Content-Type":"application/json", "X-MeshTor":server.token})
            response = conn.getresponse()
            raw = response.read()
            conn.close()
            return response.status, json.loads(raw)

        self.assertEqual(request("select-stack", id=self.key, previous="")[0], 200)
        state = request("state")[1]
        self.assertEqual(state["cards"]["challenge"], self.pack["plugins"]["challenge"])
        self.assertEqual(state["stacks"]["active"], self.key)
        stacks.select("")
        self.assertEqual(request("studio", target="chat", revision=state["revision"], code="")[0], 400)
        self.assertEqual(request("state")[1]["studio"], studio.empty())
        self.assertEqual(request("forget-stack", id=self.key, previous="")[0], 200)
        self.assertFalse(stacks.catalog()[1])

    def test_onion_invitation_over_loopback_route(self):
        # Real curl, a private SOCKS fixture and no Tor or public DNS.
        invitation = pages.create("Quay", "sky", False, False, "")["token"]
        listener = self.enterContext(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(4)
        seen = []

        def serve():
            with listener.accept()[0] as link:
                link.settimeout(4)
                with link.makefile("rb") as r:
                    methods = r.read(2)
                    r.read(methods[1])
                    link.sendall(bytes((5, 0)))
                    hello = r.read(5)
                    seen.append((hello[:4], r.read(hello[4]), r.read(2)))
                    link.sendall(bytes((5,0,0,1,127,0,0,1,0,80)))
                    seen.append(r.readline(512))
                    while r.readline(512).strip():
                        pass
                    link.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + invitation.encode())

        proxy = "socks5://127.0.0.1:" + str(listener.getsockname()[1])
        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        with patch.object(private_start, "site_route", return_value=(Mock(), proxy)):
            actual = private_start.onion_invite(AHMIA[1], dict(generation="a"*24, web=True))
        worker.join(4)
        self.assertEqual(actual, invitation)
        self.assertEqual(seen, [(bytes((5,1,0,3)), AHMIA[1].encode(), bytes((0,80))),
                                b"GET /.well-known/meshtor HTTP/1.1\r\n"])
