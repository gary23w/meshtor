"""Exercise startup navigation without GTK, a resolver, peers or the network."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch


class WebStart(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor/web.py"
        spec = importlib.util.spec_from_file_location("test_browser", source)
        module = importlib.util.module_from_spec(spec)
        gi = MagicMock()
        with patch.dict(sys.modules, {"gi": gi, "gi.repository": gi.repository}), patch.dict(os.environ):
            with patch.object(sys, "path", sys.path.copy()):
                spec.loader.exec_module(module)
        self.glib = module.GLib
        self.module = module
        b = self.b = module.Browser.__new__(module.Browser)
        b.initial = b.initial_timer = b.site = b.generation = b.pending = None
        for field in ("pool", "cancel", "entry", "spinner", "tell", "style", "drop_site",
                      "update", "portal", "views", "outside"):
            setattr(b, field, MagicMock())
        b.portal.get_uri.return_value = module.HOME
        b.closed = False
        b.tabs = None
        b.reading = False
        b.allow_scripts = b.third_party = True
        b.network("a" * 24, False, True)

    def test_only_start_request_on_ready_for_current_group(self):
        b = self.b
        b.home, b.load, b.clear_wait = MagicMock(), MagicMock(), MagicMock()
        b.owner, b.site, b.enabled, b.pending = MagicMock(), MagicMock(), True, MagicMock()
        b.preparing = "https://example.org/"
        b.owner.recv.side_effect = [BlockingIOError(), b"R", b""]
        self.assertTrue(b.revoked())
        b.load.assert_not_called()
        self.assertTrue(b.revoked())
        b.load.assert_called_once_with("https://example.org/")
        self.assertIsNone(b.pending)
        self.assertFalse(b.revoked())
        b.home.assert_called_once()

    def test_ready_stream_does_not_steal_new_input(self):
        b = self.b
        b.site, b.requested = MagicMock(), None
        b.entry.is_focus.return_value = True
        b.entry.get_text.return_value = "second.examp"
        b.load("https://first.example/")
        b.site.load_uri.assert_called_once_with("https://first.example/")
        b.entry.set_text.assert_not_called()
        b.site.grab_focus.assert_not_called()

    def test_closed_or_failed_stream_does_not_navigate(self):
        b = self.b
        b.home, b.load, b.clear_wait = MagicMock(), MagicMock(), MagicMock()
        for enabled, code in ((False, b"R"), (True, b"E"), (True, b"")):
            b.owner, b.site, b.enabled, b.pending = MagicMock(), MagicMock(), enabled, MagicMock()
            b.preparing = "https://example.org/"
            b.owner.recv.return_value = code
            b.revoked()
            self.assertIsNone(b.pending)
            b.load.assert_not_called()

    def test_one_explicit_request_only_on_readiness(self):
        b = self.b
        b.submit("example.org")
        b.submit("www.debian.org")
        self.assertEqual(b.initial, "https://www.debian.org")
        self.glib.timeout_add.assert_called_with(45000, b.expire_initial)
        b.network(b.generation, False, True)
        b.pool.submit.assert_not_called()
        b.network(b.generation, True, False)
        b.network(b.generation, True, False)
        b.pool.submit.assert_called_once_with(self.module.site_route, "a" * 24, "www.debian.org", True, 443)
        self.assertIsNone(b.initial)
        self.assertIsNone(b.initial_timer)

    def test_switch_timeout_edit_home_reload_and_disable_discard(self):
        b = self.b
        for event in (lambda: b.network("b" * 24, True, False), b.expire_initial,
                      b.cancel_initial, b.home, b.reload, lambda: b.network(b.generation, False, False)):
            b.network("a" * 24, False, True)
            b.submit("example.org")
            self.assertIsNotNone(b.initial)
            event()
            self.assertIsNone(b.initial)
            b.network(b.generation, True, False)
            b.pool.submit.assert_not_called()

    def test_closed_invalid_and_redirect_do_not_queue(self):
        b = self.b
        b.open("https://example.org/", hops=1)
        self.assertIsNone(b.initial)
        for rejected in ("https://localhost", "https://127.0.0.1", "example.mesh", "http://example.org"):
            b.submit(rejected)
            self.assertIsNone(b.initial)
        b.network(b.generation, False, False)
        b.submit("example.org")
        b.network(b.generation, True, False)
        b.pool.submit.assert_not_called()

    def test_live_visit_starts_without_waiting_for_a_reading_copy(self):
        b = self.b
        b.excerpt, b.wait_text, b.wait_box = MagicMock(), MagicMock(), MagicMock()
        b.network(b.generation, True, False)
        message = MagicMock()
        message.get_js_value.return_value.to_string.return_value = json.dumps(dict(
            visit="https://example.org/", generation=b.generation, excerpt="<b>owner</b>" * 60))
        b.message(None, message)
        b.pool.submit.assert_called_once_with(self.module.site_route, b.generation, "example.org", True, 443)
        b.excerpt.set_text.assert_called_once_with(("<b>owner</b>" * 60)[:500])
        b.excerpt.set_markup.assert_not_called()
        b.wait_timer = None
        b.clear_wait()
        b.excerpt.set_text.assert_called_with("")
        b.excerpt.hide.assert_called_once()

    def test_library_is_bound_to_the_local_page_and_generation(self):
        b = self.b
        message = MagicMock()

        def choose(generation):
            message.get_js_value.return_value.to_string.return_value = json.dumps(
                {"visit": "https://example.org/", "generation": generation})
            b.message(None, message)
        choose("b" * 24)
        self.assertIsNone(b.initial)
        b.portal.get_uri.return_value = "https://example.org/"
        choose(b.generation)
        self.assertIsNone(b.initial)
        b.portal.get_uri.return_value = self.module.HOME + "#library"
        choose(b.generation)
        self.assertEqual(b.initial, "https://example.org/")
        b.pool.submit.assert_not_called()
        b.network(b.generation, True, False)
        b.pool.submit.assert_called_once_with(self.module.site_route, b.generation, "example.org", True, 443)
