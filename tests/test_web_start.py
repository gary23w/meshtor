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
        # WindowGate imports the on-image workbench lazily during the test.
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        with patch.dict(sys.modules, {"gi": gi, "gi.repository": gi.repository}), patch.dict(os.environ):
            spec.loader.exec_module(module)
        self.glib = module.GLib
        self.module = module
        b = self.b = module.Browser.__new__(module.Browser)
        b.initial = b.initial_timer = b.site = b.generation = b.pending = b.requested = None
        for field in ("pool", "cancel", "entry", "spinner", "tell", "style", "drop_site",
                      "update", "portal", "views", "outside"):
            setattr(b, field, MagicMock())
        b.portal.get_uri.return_value = module.HOME
        b.closed = False
        b.tabs = None
        b.reading = b.submitted_get = b.retry_route = False
        b.allow_scripts = b.third_party = True
        b.network("a" * 24, False, True)

    def click_download(self, *, source=None, document=None, link=None, target=None, status=200,
                       button=1, method="GET", gesture=True, redirect=False, enabled=True,
                       popup=False, scripted=False, local=False, reading=False, age=1,
                       active=True, managed=False, release=True, uid=1000, euid=1000):
        b, web = self.b, self.module
        b.site = view = MagicMock()
        b.tabs = MagicMock(managed=managed)
        b.tabs.current.return_value = b if active else None
        b.enabled, b.reading, b.scripts = enabled, reading, True
        b.scope = ("https", "gary23w.github.io")
        b.upgrade_click = b.upgrade_link = None
        source = source or web.GARRETT_DOWNLOADS
        view.get_uri.return_value = source
        page = view.get_main_resource.return_value
        page.get_uri.return_value = document or source
        page.get_response.return_value.get_status_code.return_value = status
        hit, decision = MagicMock(), MagicMock()
        link = link or web.GARRETT_UPGRADES[0]
        hit.context_is_link.return_value = True
        hit.get_link_uri.return_value = link
        self.glib.get_monotonic_time.return_value = 10000
        b.upgrade_target(view, hit, 0)
        if release:
            self.assertFalse(b.upgrade_release(view, MagicMock(button=button)))
        self.glib.get_monotonic_time.return_value += age
        action = decision.get_navigation_action.return_value
        action.get_navigation_type.return_value = (web.WK.NavigationType.OTHER if scripted
                                                   else web.WK.NavigationType.LINK_CLICKED)
        action.is_user_gesture.return_value = gesture
        action.is_redirect.return_value = redirect
        action.get_mouse_button.return_value = button
        request = action.get_request.return_value
        request.get_uri.return_value = target or link
        request.get_http_method.return_value = method
        kind = web.WK.PolicyDecisionType.NEW_WINDOW_ACTION if popup else web.WK.PolicyDecisionType.NAVIGATION_ACTION
        with patch.object(os, "getuid", return_value=uid), patch.object(os, "geteuid", return_value=euid):
            self.assertTrue(b.decide(view, decision, kind, local))
        return decision

    def test_garrett_upgrade_requires_one_click_and_runs_only_the_local_updater(self):
        web = self.module
        base = "https://gary23w.github.io/agent-garrett/"
        for source, link in ((base, base + "?upgrade=meshtor#meshtor"),
                             (base + "#meshtor", base + "meshtor.html"),
                             (base + "?upgrade=meshtor#meshtor", base + "meshtor.html")):
            with self.subTest(source=source):
                launch = web.Gio.Subprocess.new
                launch.reset_mock()
                decision = self.click_download(source=source, link=link)
                decision.ignore.assert_called_once_with()
                decision.use.assert_not_called()
                self.b.decide(self.b.site, decision, web.WK.PolicyDecisionType.NAVIGATION_ACTION, False)
                decision.use.assert_called_once_with()
                launch.assert_called_once_with(
                    ["/usr/bin/python3", "-I", "-B", "/usr/local/lib/meshtor/garrett_update.py"],
                    web.Gio.SubprocessFlags.STDOUT_SILENCE | web.Gio.SubprocessFlags.STDERR_SILENCE)

    def test_download_links_cannot_launch_from_other_pages_or_automatic_navigation(self):
        web = self.module
        base = web.GARRETT_DOWNLOADS
        other = "https://gary23w.github.io/other/"
        for case in (dict(gesture=False), dict(redirect=True), dict(scripted=True), dict(enabled=False),
                     dict(release=False), dict(button=2), dict(popup=True), dict(local=True),
                     dict(managed=True), dict(active=False), dict(method="POST"), dict(status=404),
                     dict(reading=True), dict(uid=0, euid=0), dict(euid=0), dict(age=2_000_001),
                     dict(source=other), dict(document=other), dict(source=base + "?upgrade=other"),
                     dict(source=base.replace("https:", "http:")), dict(source=base.replace(".io/", ".io.example/")),
                     dict(source=base.replace("https://", "https://name@")),
                     dict(link=base + "meshtor.html?url=other"), dict(link=base + "?upgrade=meshtor"),
                     dict(link=base + "meshtor.html#setup"), dict(link=other + "meshtor.html"),
                     dict(link=web.GARRETT_UPGRADES[0], target=web.GARRETT_UPGRADES[1])):
            with self.subTest(**case):
                self.click_download(**case)
                web.Gio.Subprocess.new.assert_not_called()

    def test_window_polls_once_and_never_reuses_a_late_permission(self):
        with patch.object(self.module, "ThreadPoolExecutor") as pool:
            gate = self.module.WindowGate()
        self.glib.get_monotonic_time.return_value = 1000
        page, second, fresh = MagicMock(), MagicMock(), MagicMock()
        submit = pool.return_value.submit
        future = submit.return_value
        data = {"web": True, "generation": "f"*24, "waiting": False}
        future.cancelled.return_value = False
        future.exception.return_value = None
        future.result.return_value = data
        gate.attach(page)
        gate.attach(second)
        gate.detach(page)
        self.assertEqual(submit.call_count, 1)
        with patch("appearance.read", return_value="Standard"):
            gate.result(future, (page,))
            page.gate_result.assert_not_called()
            second.gate_result.assert_not_called()
            self.assertEqual(submit.call_count, 2)
            gate.attach(fresh)
            gate.result(future, (second,))
            self.assertEqual(submit.call_count, 3)
            gate.result(future, (second, fresh))
            self.assertEqual(submit.call_count, 3)
            fresh.gate_result.assert_called_once_with(data, "Standard")
            self.glib.timeout_add.assert_called_once_with(1800, gate.refresh)
            gate.detach(fresh)
            gate.detach(second)
            self.glib.source_remove.assert_called_once()
            gate.close()
            gate.result(future, (second,))
            self.assertEqual(submit.call_count, 3)

    def test_failed_control_read_closes_all_live_tabs(self):
        b = self.b
        b.portal = None
        b.site = MagicMock()
        b.home = MagicMock()
        b.route_badge = MagicMock()
        b.gate_result(None, "0rcus")
        b.home.assert_called_once()
        self.assertFalse(b.enabled)

    def test_search_needs_a_separate_explicit_action(self):
        b = self.b
        b.search_button = MagicMock()
        b.submit = MagicMock()
        b.entry.get_text.return_value = "privacy tools"
        b.enter(b.entry)
        b.submit.assert_not_called()
        b.search_button.show.assert_called_once()
        b.search_terms()
        self.assertTrue(b.submit.call_args.args[0].endswith(".onion/lite/?q=privacy+tools"))
        for text in ("https://example.org", "example.org", "foo.mesh", "a@b", "C:\\docs", "/home/user",
                     "foo:pass", "token=secret", "empty\nquery", "bad.onion", "   "):
            self.assertIsNone(self.module.search_link(text))
        b.submit.reset_mock()
        b.entry.get_text.return_value = "example.org"
        b.enter(b.entry)
        b.submit.assert_called_once_with("example.org")

    def test_onion_search_uses_lite_and_preserves_old_searches(self):
        root = "https://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion/"
        lite = root + "lite/"
        nav = self.module.navigation_address
        self.assertEqual(self.module.start_sites()["DuckDuckGo"], lite)
        self.assertEqual(self.module.search_link("c++ café"), lite + "?q=c%2B%2B+caf%C3%A9")
        for url in [root, root[:-1], root[8:-1], lite, root.replace("https:", "http:")]:
            self.assertEqual(nav(url), lite)
        self.assertEqual(nav(root + "?q=mine%2Bcraft"), lite + "?q=mine%2Bcraft")
        for url in [root + "?q=a&t=b", root + "#fragment", root + "settings",
                    root + "html/?q=debian", "https://duckduckgo.com/",
                    root.replace("https://", "https://sub.")]:
            self.assertEqual(nav(url), url)
        self.b.tabs = MagicMock(managed=True)
        self.b.entry.get_text.return_value = "private search"
        self.b.search_button = MagicMock()
        self.b.submit = MagicMock()
        self.b.search_terms()
        self.b.submit.assert_not_called()

    def test_stop_control_is_on_toolbar_until_idle(self):
        b = self.b
        b.loading = False
        for field in ("back", "forward", "settings", "badge", "refresh"):
            setattr(b, field, MagicMock())
        b.pending = MagicMock()
        self.module.Browser.update(b)
        self.assertTrue(b.loading)
        b.refresh.set_tooltip_text.assert_called_with("Stop (Esc)")
        b.pending = None
        self.module.Browser.update(b)
        self.assertFalse(b.loading)
        b.refresh.set_tooltip_text.assert_called_with("Reload (Ctrl+R)")
        b.entry.set_progress_fraction.assert_called_with(0)

    def test_background_page_cannot_reopen_a_discarded_tab(self):
        b = self.b
        b.tabs = MagicMock()
        b.site, b.enabled = MagicMock(), True
        b.new_tab(MagicMock(), "https://example.org")
        b.tabs.add.assert_not_called()
        b.new_tab(b.site, "https://example.org")
        b.tabs.add.assert_called_once_with("https://example.org", source=b)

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

    def test_only_matching_failed_https_navigation_waits_for_confirmation(self):
        b = self.b
        b.enabled, b.allow_scripts, b.third_party = True, True, True
        for target, previous, retry, expected in (
            ("https://example.org/", None, False, False),
            ("https://example.org/", "https://example.org/", True, True),
            ("https://example.org/other", "https://example.org/", True, False),
            (self.module.SEARCH_PAGE, self.module.SEARCH_PAGE, True, False),
        ):
            b.requested, b.retry_route = previous, retry
            b.open(target, reset=True)
            self.assertIs(b.pool.submit.call_args.kwargs["confirm"], expected)

    def test_manual_retry_replaces_stale_route_only_before_commit(self):
        b = self.b
        b.site, b.open, b.clear_wait = MagicMock(), MagicMock(), MagicMock()
        b.requested = "https://example.org/"
        b.site.get_uri.return_value = b.requested
        b.first_document = None
        b.submitted_get = True
        b.scripts = False
        error = MagicMock()
        error.matches.return_value = False
        started = self.module.WK.LoadEvent.STARTED
        b.failed(b.site, started, b.requested, error)
        b.open.assert_not_called()
        b.site.reload.assert_not_called()
        b.reload()
        b.open.assert_called_once_with(b.requested, reset=True, scripts=False)
        b.open.reset_mock()
        b.submitted_get = b.retry_route = False
        b.failed(b.site, started, b.requested, error)
        b.reload()
        b.open.assert_not_called()
        b.site.reload.assert_called_once_with()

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
        b.pool.submit.assert_called_once_with(self.module.site_route, "a" * 24, "www.debian.org", True, 443, confirm=False)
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
        b.pool.submit.assert_called_once_with(self.module.site_route, b.generation, "example.org", True, 443, confirm=False)
        b.excerpt.set_text.assert_called_once_with(("<b>owner</b>" * 60)[:500])
        b.excerpt.set_markup.assert_not_called()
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
        b.pool.submit.assert_called_once_with(self.module.site_route, b.generation, "example.org", True, 443, confirm=False)
