"""Style isolation, signed optional prints, native presentation and regressions."""
import http.client
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import appearance
from hub import Hub
import networks
import pages
from portal import LocalServer
import studio

COAST = "print1-000110-aa381b"
RAIL = "print1-112001-ffc270"
FERN = "print1-220210-d5e87f"


class Preferences(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(appearance, "path", return_value=self.home / "appearance"))
        self.file = self.home / "studio.json"

    def test_print_format_and_readability(self):
        for i, colors in enumerate(studio.INKS):
            for scene in range(4):
                self.assertTrue(studio.valid(f"print1-{i}{scene}0110-" + colors[7][1:]))
        for code in (None, {}, [], True, COAST + "\n", COAST + "A", "print1-600110-aa381b",
                     "print1-010112-aa381b", "print1-000110-faf4df", "print1-112001-333333",
                     "print1-000110-ABCDEF", "print1-000110-url(x)", "a" * 16384):
            self.assertFalse(studio.valid(code))
            if code is not None:
                with self.assertRaises(ValueError):
                    studio.save(studio.empty(), dict(target="web", code=code))
        self.assertFalse(self.file.exists())

    def test_collecting_is_explicit_and_reset_is_independent(self):
        self.assertEqual(studio.read(), studio.empty())
        self.assertFalse(self.file.exists())
        original = studio.save(studio.empty(), dict(target="set", code=COAST, secret="not recorded"))
        self.assertEqual(original["earned"], [])
        self.assertNotIn("not recorded", self.file.read_text())
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        book = studio.save(original, dict(target="album", collect=True, pin=""))
        for destination, code in (("chat", COAST), ("mail", RAIL), ("web", COAST)):
            self.assertFalse(studio.save(book, dict(target=destination, code=code))["earned"])
        for destination, code in (("web", RAIL), ("mail", FERN), ("tools", "print1-532010-fafafa"),
                                  ("chat", RAIL), ("set", RAIL), ("chat", RAIL)):
            book = studio.save(book, dict(target=destination, code=code, source=code))
        self.assertNotIn("remix", book["earned"])
        book = studio.save(book, dict(target="mail", code=COAST, source=RAIL))
        self.assertCountEqual(book["earned"], list(studio.STAMPS))
        book = studio.save(book, dict(target="album", collect=True, pin="mail"))
        self.assertEqual(studio.Look("chat").pin, "✉")
        self.assertEqual(studio.Look("mail").palette.accent, "#aa381b")
        self.assertEqual(studio.Look("tools").face, "DejaVu Sans Mono")
        paused = studio.save(book, dict(target="album", collect=False, pin="mail"))
        self.assertFalse(studio.Look("mail").pin)
        wiped = studio.save(paused, dict(target="clear-album"))
        self.assertEqual(wiped["looks"], book["looks"])
        self.assertEqual(wiped["earned"], [])
        with self.assertRaises(ValueError):
            studio.save(wiped, dict(target="album", collect=True, pin="mail"))
        self.assertEqual(studio.read(), wiped)
        self.assertEqual(studio.save(wiped, dict(target="set", code="")), studio.empty())
        self.assertEqual(original["earned"], [])

    def test_accessibility_corruption_and_failed_writes(self):
        appearance.write("Agent Garrett")
        look = studio.save(studio.empty(), dict(target="mail", code=FERN))
        self.assertEqual(appearance.read(), "Agent Garrett")
        self.assertEqual(studio.Look("chat").palette, appearance.THEMES["Agent Garrett"])
        appearance.save_access(True, False)
        self.assertEqual(studio.Look("mail").size, 2)
        appearance.save_access(True, True)
        self.assertIsNone(studio.Look("mail").code)
        self.assertEqual(studio.read(), look)
        with patch.object(studio, "save_preference", side_effect=OSError), self.assertRaises(OSError):
            studio.save(look, dict(target="set", code=COAST))
        self.assertEqual(studio.read(), look)
        for bad in (b"x" * 1025, b"[]", b"null", b"\xff", b'{"malformed":1}',
                    json.dumps(dict(look, earned=[{}])).encode(), json.dumps(dict(look, pin="tools")).encode(),
                    json.dumps(dict(look, looks={"mail":"file:///tmp"})).encode()):
            self.file.write_bytes(bad)
            self.assertEqual(studio.read(), studio.empty())

    def test_portal_scopes_revision_and_origin(self):
        hub = Hub("private", "/nonexistent")
        self.addCleanup(hub.close)
        server = LocalServer(hub, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        def request(payload, token=server.token):
            conn = http.client.HTTPConnection(server.host, timeout=3)
            conn.request("POST", "/api", json.dumps(payload), {
                "Origin": "http://" + server.host, "Content-Type": "application/json", "X-MeshTor": token})
            response = conn.getresponse()
            raw = response.read()
            conn.close()
            return response.status, json.loads(raw) if raw else None

        before = hub.state()
        action = dict(action="studio", generation=hub.generation, revision=0, code=COAST, target="set")
        self.assertEqual(request(action, "bad")[0], 403)
        for changes in (dict(generation="stale"), dict(target="image"), dict(code="<script>"),
                        dict(target="album", collect="yes", pin="")):
            self.assertEqual(request(dict(action, **changes))[0], 400)
        self.assertFalse(self.file.exists())
        self.assertEqual(request(action)[0], 200)
        self.assertEqual(request(dict(action, code=RAIL))[0], 400)
        _, data = request(dict(action="state"))
        self.assertEqual(data["studio"], studio.read())
        self.assertEqual(data["revision"], 1)
        self.assertEqual(hub.state(), before)
        self.assertNotIn(COAST, pages.wire(hub.chat_directory()))
        self.assertNotIn(COAST, pages.wire(hub.browser_gate()))
        self.assertNotIn(COAST, pages.wire(hub.indicator()))


class Internets(unittest.TestCase):
    def setUp(self):
        self.h = Hub("global", "/nonexistent")
        self.addCleanup(self.h.close)
        self.change("create", title="Records", color="sky")

    def change(self, action, **fields):
        return self.h.change(dict(action=action, generation=self.h.generation, **fields))

    def test_local_override_never_published_or_used_as_identity(self):
        generation = self.h.generation
        before = self.h.state()
        key = self.h.active
        with patch.object(self.h, "routes") as routes, patch.object(self.h, "persist") as persist:
            self.change("local-look", previous="", code=COAST)
            routes.assert_not_called()
            persist.assert_not_called()
        self.assertEqual(self.h.state(), before)
        with self.assertRaises(pages.Problem):
            self.change("local-look", previous="", code=FERN)
        with self.assertRaises(pages.Problem):
            self.change("local-look", previous=COAST, code="broken")
        self.change("switch", id="global")
        self.assertNotIn("look", self.h.record)
        with self.assertRaises(pages.Problem):
            self.change("local-look", previous="", code=FERN)
        self.change("switch", id=key)
        self.assertEqual(self.h.record["look"], COAST)
        with self.assertRaises(pages.Problem):
            self.h.change(dict(action="local-look", previous=COAST, code=FERN, generation=generation))
        self.change("local-look", previous=COAST, code="")
        self.assertNotIn("look", self.h.record)

    def test_saved_override_follows_encrypted_profile_and_forget(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as home, patch.object(Path,"home",return_value=Path(home)), \
                patch.object(networks,"available",return_value=True):
            self.h.storage = True
            self.change("local-look", previous="", code=COAST)
            self.assertFalse(pages.load(False))
            self.change("save", save=True)
            self.change("local-look", previous=COAST, code=RAIL)
            key = self.h.active
            self.assertEqual(pages.load(False)[key]["look"], RAIL)
            with patch.object(networks, "read", return_value={key: dict(self.h.record, look="damaged")}):
                loaded = pages.load(False)[key]
                self.assertNotIn("look", loaded)
                self.assertEqual(loaded["owner"], self.h.record["owner"])
            self.change("forget", id=key)
            self.assertFalse(pages.load(False))

    def test_optional_print_travels_as_an_ordinary_signed_page(self):
        self.change("local-look", previous="", code=FERN)
        self.change("share-look", version=1, code=COAST)
        doc = self.h.record["doc"]
        self.assertEqual(pages.document(doc)["pages"], {"style.mesh":{"label":"Internet style","body":COAST}})
        self.assertFalse(self.h.record["listed"])
        visitor = Hub("global", "/nonexistent")
        self.addCleanup(visitor.close)
        visitor.change(dict(action="join", generation=visitor.generation, token=self.h.record["token"]))
        visitor.challenges["host"] = nonce = secrets.token_hex(12)
        packet = pages.signed(self.h.record, "front-v1", [nonce, doc])
        self.assertNotIn(FERN, packet)
        with self.assertRaises(pages.Problem):
            visitor.receive("host", packet.replace(COAST, RAIL), time.monotonic())
        visitor.receive("host", packet, time.monotonic())
        self.assertEqual(visitor.view, doc)
        self.assertNotIn("look", visitor.record)
        with self.assertRaises(pages.Problem):
            visitor.change(dict(action="share-look", generation=visitor.generation, version=2, code=RAIL))
        self.change("share-look", version=2, code=RAIL)
        self.change("remove", name="style.mesh")
        self.assertFalse(self.h.record["doc"]["pages"])
        self.assertEqual(self.h.record["look"], FERN)

    def test_stale_publish_collisions_and_capacity_leave_pages_intact(self):
        for version, code in ((0, COAST), (1,"https://example.org")):
            with self.assertRaises(pages.Problem):
                self.change("share-look", version=version, code=code)
        self.change("put", name="style.mesh", label="Notes", body="Keep this")
        with self.assertRaises(pages.Problem):
            self.change("share-look", version=2, code=RAIL)
        self.assertEqual(self.h.record["doc"]["pages"]["style.mesh"]["body"],"Keep this")
        self.change("remove", name="style.mesh")
        for i in range(16):
            self.change("put", name=f"p{i}.mesh", label="Page", body="Full")
        before = self.h.state()
        with self.assertRaises(pages.Problem):
            self.change("share-look", version=before["doc"]["version"], code=COAST)
        self.assertEqual(self.h.state(), before)


@unittest.skipUnless(os.getenv("MESHTOR_TEST_DISPLAY") and
                     os.getenv("MESHTOR_TEST_DISPLAY") == os.getenv("DISPLAY"), "Use an isolated test display")
class Native(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(appearance, "path", return_value=home / "appearance"))
        self.enterContext(patch.object(appearance.Theme, "app_icon", return_value=str(LIB / "browser/mark.png")))

    def test_pictures_and_tk_draft(self):
        import desk
        import chat
        import tkinter as tk
        for code in (COAST, RAIL, FERN):
            studio.save(studio.read(), dict(target="chat", code=code))
            self.assertEqual(studio.Look("chat").picture(186).get_width(),186)
        root = tk.Tk()
        self.addCleanup(root.destroy)
        # The installed launcher uses a 64 px icon. The portal source is 256 px.
        icon = appearance.path().with_name("chat.png")
        tk.PhotoImage(master=root, file=str(LIB / "browser/mark.png")).subsample(4).write(str(icon), format="png")
        self.enterContext(patch.object(appearance.Theme, "app_icon", return_value=str(icon)))
        look = studio.Look("chat")
        with patch.object(chat, "LOOK", look), patch.object(desk, "LOOK", look), patch.object(chat, "Link"):
            app = chat.Chat(root)
            app.compose.insert("end", "Keep this unsent")
            root.update()
            self.assertIn(look.face, str(app.text["font"]))
            self.assertEqual(str(app.text["state"]), "disabled")
            for geometry in ("724x454", "1024x662"):
                root.geometry(geometry)
                root.update()
                self.assertEqual(app.compose.get(), "Keep this unsent")
                self.assertTrue(app.neighbors.winfo_ismapped())
                self.assertTrue(app.sendbtn.winfo_ismapped())

    def test_mail_restyles_without_resetting_account_or_message(self):
        import mail_app
        from types import SimpleNamespace
        account = SimpleNamespace(email="me@example.org", can_send=True, close=lambda:None)
        app = mail_app.Mail()
        try:
            app.accounts = [account]
            app.active = account
            app.compose()
            app.to.set_text("you@example.org")
            app.subject.set_text("Notes")
            buf = app.body.get_buffer()
            buf.set_text("Plain text draft")
            for code in (COAST, FERN, RAIL, ""):
                studio.save(studio.read(), dict(target="mail", code=code))
                app.apply_print()
                self.assertIs(app.active, account)
                self.assertEqual(app.to.get_text(), "you@example.org")
                self.assertEqual(app.subject.get_text(), "Notes")
                self.assertIs(app.body.get_buffer(), buf)
                self.assertEqual(buf.get_text(*buf.get_bounds(), False), "Plain text draft")
        finally:
            mail_app.Gtk.StyleContext.remove_provider_for_screen(app.window.get_screen(), app.style)
            with patch.object(mail_app.Gtk, "main_quit"):
                app.window.destroy()
