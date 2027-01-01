"""No Tor, LAN or real profile required."""
import http.client
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import networks
import pages
from hub import Hub
from portal import LocalServer


def change(h, op, **args):
    return h.change(dict(generation=h.generation, action=op, **args))


class Internets(unittest.TestCase):
    def setUp(self):
        self.h = Hub("global", "/nonexistent")
        self.addCleanup(self.h.close)
        self.a = pages.create("Lab", "sky", True, False, "")

    def test_gate_wait_wakes_only_after_ack_and_releases_lock(self):
        hub = self.h
        result = []
        waiting = threading.Event()
        observe = hub.browser_gate

        def observed():
            state = observe()
            waiting.set()
            return state

        with patch.object(hub, "browser_gate", observed):
            worker = threading.Thread(target=lambda: result.append(hub.wait_browser_gate()))
            worker.start()
            self.assertTrue(waiting.wait(1))
            with hub.lock:
                hub.zone = Mock()
                hub.zone.sock.recv.return_value = b"OK\n"
                hub.routes()
            worker.join(1)
        self.assertEqual(result, [dict(generation=hub.generation, web=True, waiting=False)])
        with patch.object(hub.gate_changed, "wait") as blocked:
            self.assertTrue(hub.wait_browser_gate()["web"])
            hub.record["web"] = False
            self.assertEqual(hub.wait_browser_gate(), dict(generation=hub.generation, web=False, waiting=False))
            blocked.assert_not_called()

    def test_gate_timeout_and_failed_setup_never_authorize_a_request(self):
        hub = self.h
        hub.zone = Mock()
        hub.zone.sock.recv.return_value = b"NO\n"
        hub.routes()
        with patch.object(hub.gate_changed, "wait") as pause:
            self.assertEqual(hub.wait_browser_gate(), dict(generation=hub.generation, web=False, waiting=True))
            pause.assert_called_once_with(.45)

    def test_gate_wait_is_bounded_and_only_available_after_authorization(self):
        with LocalServer(self.h, 0) as server, patch.object(self.h, "wait_browser_gate",
                                                            wraps=self.h.browser_gate) as waiter:
            threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
            def request(token, wait):
                conn = http.client.HTTPConnection(server.host, timeout=2)
                try:
                    headers = {"Origin": "http://" + server.host, "X-MeshTor": token,
                               "Content-Type": "application/json"}
                    conn.request("POST", "/api", json.dumps(dict(action="browser-gate", wait=wait)), headers)
                    res = conn.getresponse()
                    return res.status, res.read()
                finally:
                    conn.close()
            try:
                self.assertEqual(request("bad", True)[0], 403)
                self.assertEqual(json.loads(request(server.token, "true")[1]), self.h.browser_gate())
                with patch.object(server.gate_waiters, "acquire", return_value=False):
                    self.assertEqual(json.loads(request(server.token, True)[1]), self.h.browser_gate())
                waiter.assert_not_called()
                self.assertEqual(json.loads(request(server.token, True)[1]), self.h.browser_gate())
                waiter.assert_called_once_with()
            finally:
                server.shutdown()

    def test_web_access_changes_invalidate_pending_requests(self):
        before = self.h.generation
        change(self.h, "preferences", color="amber", web=True)
        self.assertEqual(before, self.h.generation)
        change(self.h, "preferences", color="amber", web=False)
        closed = self.h.generation
        self.assertNotEqual(before, closed)
        change(self.h, "preferences", color="amber", web=True)
        self.assertNotIn(self.h.generation, (before, closed))
        with self.assertRaises(pages.Problem):
            self.h.change(dict(action="preferences", color="amber", generation=before, web=False))

    def test_listing_signature_and_expiration(self):
        announcement = pages.listing(self.a, 500)
        key, ad = pages.read_listing(announcement, 510)
        self.assertEqual(key, pages.details(self.a["token"])["id"])
        self.assertFalse(ad["locked"])
        for data, when in [(announcement, 580), (announcement, 460),
                           (announcement.replace("Lab", "New"), 510)]:
            with self.assertRaises(pages.Problem):
                pages.read_listing(data, when)
        self.a["listed"] = False
        with self.assertRaises(pages.Problem):
            pages.listing(self.a, 500)

    def test_fresh_owner_message_only(self):
        change(self.h, "join", token=self.a["token"])
        self.h.challenges["contact"] = nonce = secrets.token_hex(16)
        data = pages.signed(self.a, "front-v1", [nonce, self.a["doc"]])
        for forged in [data.replace("Lab", "New"), data.replace(nonce, "0"*32),
                       pages.signed(pages.create("Eve", "mint", False, False, ""),
                                    "front-v1", [nonce, self.a["doc"]])]:
            with self.assertRaises(pages.Problem):
                self.h.receive("contact", forged, time.monotonic())
        self.assertIsNone(self.h.view)
        self.h.receive("contact", data, time.monotonic())
        self.assertEqual(self.h.view["title"], "Lab")
        with self.assertRaises(pages.Problem):
            self.h.receive("contact", data, time.monotonic())

    def test_secret_never_in_view_or_directory(self):
        password = secrets.token_urlsafe(16)
        change(self.h, "create", title="Owner", listed=True, password=password, color="sky")
        change(self.h, "put", name="local.mesh", label="Room", body="Private reading")
        raw = pages.wire(self.h.state())
        ad = pages.listing(self.h.record, 0)
        for value in [password, self.h.record["owner"], self.h.record["secret"]]:
            self.assertNotIn(value, raw + ad)
        self.assertNotIn("Private reading", ad)
        self.assertNotIn("local.mesh", ad)
        token = self.h.record["token"]
        self.assertNotIn(token, raw)
        self.assertEqual(self.h.record["secret"], pages.join(token, password, "", False)["secret"])
        with self.assertRaises(pages.Problem):
            pages.join(token, "wrong password for test", "", False)

    def test_stale_window_and_private_names(self):
        prev = self.h.generation
        change(self.h, "create", title="Owner", color="sky")
        with self.assertRaises(pages.Problem):
            self.h.change(dict(action="edit", generation=prev))
        for name in ["a.onion", "invalid", "bad name.mesh", "home.mesh", "../test.mesh", "y.x.mesh"]:
            with self.assertRaises(pages.Problem):
                change(self.h, "put", name=name, label="X", body="Value")
        self.assertFalse(self.h.web())
        self.assertEqual(self.h.effective_doc()["pages"], {})
        change(self.h, "put", name="sensor.mesh", label="Temperature", body="21")
        change(self.h, "preferences", start="sensor.mesh", web=False)
        key = self.h.active
        change(self.h, "switch", id="global")
        self.assertTrue(self.h.web())
        self.assertEqual(self.h.state()["start"], "home.mesh")
        change(self.h, "switch", id=key)
        self.assertEqual(self.h.state()["start"], "sensor.mesh")

    def test_offline_and_private_boot(self):
        for mode in ("private", "offline"):
            h = Hub(mode, "/nonexistent")
            self.addCleanup(h.close)
            with self.assertRaises(pages.Problem):
                change(h, "create", title="X", color="sky", listed=True)
            change(h, "create", title="X", color="sky")
            self.assertFalse(h.record["listed"])
            if h.offline:
                with self.assertRaises(pages.Problem):
                    pages.join(self.a["token"], "", "192.168.0.5", True)
                change(h, "preferences", web=True)
                self.assertFalse(h.web())
                for address in ("127.0.0.1", "8.8.8.8", "example.org", "::1", "192.168.1.1:23"):
                    with self.assertRaises(ValueError):
                        pages.join(h.record["token"], "", address, True)
                self.assertEqual(pages.local_ip("192.168.0.5"), "192.168.0.5")

    def test_explicit_encrypted_storage(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as directory, \
                patch.object(Path, "home", return_value=Path(directory)), \
                patch.object(networks, "available", return_value=True):
            self.h.storage = True
            change(self.h, "create", title="Owner", color="sky")
            self.assertFalse(pages.load(False))
            change(self.h, "save", save=True)
            change(self.h, "put", name="lab.mesh", label="Power", body="On")
            key = self.h.active
            record = pages.load(False)[key]
            self.assertEqual(record["doc"]["pages"]["lab.mesh"]["body"], "On")
            self.assertEqual(record["owner"], self.h.record["owner"])
            self.assertEqual((Path(directory)/".local/share/meshtor/internets.json").stat().st_mode & 0o777, 0o600)
            change(self.h, "forget", id=key)
            self.assertFalse(pages.load(False))

    def test_reject_cross_origin_and_framing(self):
        server = LocalServer(self.h, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        def request(headers=None):
            conn = http.client.HTTPConnection(server.host, timeout=3)
            if headers is not None:
                conn.request("POST", "/api", '{"action":"state"}', headers)
            else:
                conn.request("GET", "/")
            r = conn.getresponse()
            body = r.read()
            conn.close()
            return r, body
        r, body = request()
        self.assertEqual(r.status, 200)
        self.assertIn(server.token.encode(), body)
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertIn("no-store", r.headers["Cache-Control"])
        good = {"Origin": "http://" + server.host, "X-MeshTor": server.token, "Content-Type": "application/json"}
        self.assertEqual(json.loads(request(good)[1])["active"], "global")
        for key, val in (("Host", "example.org"), ("Origin", "null"), ("X-MeshTor", "wrong"),
                         ("Sec-Fetch-Site", "cross-site"), ("Content-Type", "text/plain")):
            self.assertEqual(request({**good, key: val})[0].status, 403)


if __name__ == "__main__":
    unittest.main()
