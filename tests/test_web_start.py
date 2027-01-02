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
        b.history = module.SiteHistory()
        b.chrome = MagicMock()
        b.initial = b.initial_timer = b.site = b.generation = b.pending = b.requested = None
        b.wait_source = b.first_document = None
        b.location_source = None
        b.queued_at = b.route_at = b.navigation_at = b.clock_start = b.page_finished = None
        b.timing = MagicMock()
        b.timing.get_visible.return_value = False
        b.images, b.wait_images = True, MagicMock()
        for field in ("pool", "cancel", "entry", "spinner", "tell", "style", "drop_site",
                      "update", "portal", "views", "outside"):
            setattr(b, field, MagicMock())
        b.portal.get_uri.return_value = module.HOME
        b.closed = False
        b.tabs = None
        b.reading = b.submitted_get = b.retry_route = False
        b.scope = None
        b.allow_scripts = b.third_party = b.scripts = False
        b.upgrade_offer, b.upgrade_button = None, MagicMock()
        b.account_route = False
        b.network("a" * 24, False, True)

    def test_tabs_and_progress_use_fills_without_accent_lines(self):
        self.b.window = MagicMock()
        for name, palette in self.module.appearance.THEMES.items():
            with self.subTest(theme=name):
                self.module.Browser.style(self.b, name, None, self.module.appearance.Personal())
                css = self.b.chrome.css.load_from_data.call_args.args[0].decode()
                self.assertNotRegex(css, r"box-shadow:\s*inset")
                self.assertIn(f"#pages tab:checked {{ background:{palette.panel}", css)
                self.assertIn(f"#toolbar entry progress {{ background:{palette.raised}", css)

    def test_browser_only_starts_the_portal_while_still_requested(self):
        b = self.b
        b.install_portal = MagicMock()
        b.start_portal()
        b.portal, b.closed = None, True
        b.start_portal()
        b.install_portal.assert_not_called()
        b.closed = False
        b.start_portal()
        b.install_portal.assert_called_once_with()

    def test_public_images_require_a_fresh_explicit_portal_action(self):
        b = self.b
        b.enabled = b.images = True
        b.open = MagicMock()
        request = MagicMock()
        data = {"generation": "b" * 24, "publicImages": {}}
        def fire():
            request.get_js_value.return_value.to_string.return_value = json.dumps(data)
            b.message(None, request)
        with patch("webassets.prepare", return_value=("https://www.example.org", 0, "", [])) as prep:
            fire()
            data["generation"] = b.generation
            b.tabs = MagicMock(managed=True)
            fire()
            b.tabs = None
            b.reading = True
            fire()
            b.images = b.reading = False
            fire()
            b.images = True
            b.portal.get_uri.return_value = "https://www.example.org/"
            fire()
            prep.assert_not_called()
            b.portal.get_uri.return_value = self.module.HOME
            fire()
            b.open.assert_called_once_with("https://www.example.org/", reset=True)

    def test_site_image_approval_is_consumed_once(self):
        import time
        b, view, decision = self.b, MagicMock(), MagicMock()
        root = "https://www.example.org"
        pack = (root, time.time() + 300, "v1=" + "a"*64, [b"test"])
        response = decision.get_response.return_value
        response.get_status_code.return_value = 200
        response.get_mime_type.return_value = "text/html"
        response.get_uri.return_value = root + "/"
        response.get_http_headers.return_value.get_list.side_effect = {
            "MeshTor-Images": pack[2], "Cache-Control": "public, max-age=12"}.get
        decision.get_request.return_value.get_http_method.return_value = "GET"
        b.site = view
        b.images = b.enabled = b.submitted_get = True
        install = view.get_user_content_manager.return_value.add_style_sheet
        for attr, val in [("images", False), ("reading", True), ("enabled", False),
                          ("tabs", MagicMock(managed=True)), ("submitted_get", False)]:
            b.image_pack = pack
            with patch.object(b, attr, val):
                b.image_response(view, decision)
            self.assertIsNone(b.image_pack)
            install.assert_not_called()
        b.image_pack = pack
        b.image_response(view, decision)
        b.image_response(view, decision)
        install.assert_called_once()
        self.assertIsNone(b.image_pack)

    def test_cache_only_the_engine_feature_list(self):
        web = self.module
        features = web.WK.Settings.get_all_features.return_value
        features.get_length.return_value = 2
        blocked, unrelated = MagicMock(), MagicMock()
        blocked.get_identifier.return_value = "AsyncClipboardAPI"
        unrelated.get_identifier.return_value = "Other"
        features.get.side_effect = [blocked, unrelated]
        self.assertEqual(web.blocked_features(), (blocked,))
        self.assertEqual(web.blocked_features(), (blocked,))
        web.WK.Settings.get_all_features.assert_called_once_with()

    def test_full_page_and_optional_centered_margins(self):
        area = MagicMock()
        area.get_allocated_width.return_value = 1280
        area.get_allocated_height.return_value = 658
        allocation = MagicMock()
        for rounded, expected in [(False, (0, 0, 1280, 658)), (True, (40, 29, 1200, 600))]:
            toggle = MagicMock()
            toggle.get_active.return_value = rounded
            self.b.size_changed(toggle)
            self.b.position(area, MagicMock(), allocation)
            self.assertEqual((allocation.x, allocation.y, allocation.width, allocation.height), expected)
        self.assertEqual(self.b.outside.queue_resize.call_count, 2)

    def test_edit_commands_only_target_the_focused_editor(self):
        b = self.b
        b.window, b.find, b.site = MagicMock(), MagicMock(), MagicMock()
        for editor in (b.entry, b.find):
            b.window.get_focus.return_value = editor
            self.assertTrue(b.edit("Paste"))
            editor.emit.assert_called_once_with("paste-clipboard")
        b.site.execute_editing_command.assert_not_called()
        b.window.get_focus.return_value = b.site
        self.assertTrue(b.edit("Copy"))
        b.site.execute_editing_command.assert_called_once_with("Copy")
        b.window.get_focus.return_value = b.portal
        self.assertFalse(b.edit("Paste"))
        b.site = None
        self.assertTrue(b.edit("Paste"))
        b.portal.execute_editing_command.assert_called_once_with("Paste")
        b.tabs = MagicMock(managed=True)
        self.assertFalse(b.edit("Copy"))
        b.portal.execute_editing_command.assert_called_once_with("Paste")

    def test_local_menu_only_offers_text_editing(self):
        view, web = MagicMock(), self.module
        web.text_menu(view)
        callbacks = dict(call.args for call in view.connect.call_args_list)
        self.assertNotIn("mouse-target-changed", callbacks)
        click = callbacks["button-release-event"]
        event = MagicMock(type=web.Gdk.EventType.BUTTON_RELEASE, button=1)
        self.assertFalse(click(view, event))
        web.Gtk.Menu.assert_not_called()
        event.button = 3
        items = {}
        web.Gtk.MenuItem.new_with_label.side_effect = lambda label: items.setdefault(label, MagicMock())
        self.assertTrue(click(view, event))
        self.assertEqual(list(items), ["Cut", "Copy", "Paste", "Select all"])
        view.execute_editing_command.assert_not_called()
        items["Paste"].connect.call_args.args[1](None)
        view.execute_editing_command.assert_called_once_with("Paste")

    def test_link_menu_rejects_local_files_and_stale_targets(self):
        view, web, hit, open_tab = MagicMock(), self.module, MagicMock(), MagicMock()
        web.text_menu(view, links=True, open_tab=open_tab)
        callbacks = dict(call.args for call in view.connect.call_args_list)
        event = MagicMock(type=web.Gdk.EventType.BUTTON_RELEASE, button=3)
        hit.context_is_link.return_value = True
        for uri in ("file:///etc/hosts", "https://example.org/", None):
            items = {}
            web.Gtk.MenuItem.new_with_label.side_effect = lambda label: items.setdefault(label, MagicMock())
            if uri is None:
                callbacks["load-changed"](view, None)
            else:
                hit.get_link_uri.return_value = uri
                callbacks["mouse-target-changed"](view, hit, 0)
            callbacks["button-release-event"](view, event)
            if uri and uri.startswith("https:"):
                items["Open link in new tab"].connect.call_args.args[1](None)
                open_tab.assert_called_once_with(view, uri)
            else:
                self.assertNotIn("Open link in new tab", items)
                self.assertNotIn("Copy link address", items)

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

    def test_garrett_upgrade_requires_native_confirmation_and_only_runs_the_local_updater(self):
        web, b = self.module, self.b
        for field in ("notice", "alert", "retry", "search_button"):
            setattr(b, field, MagicMock())
        del b.tell  # Exercise real notice dismissal and one-shot consent.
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
                launch.assert_not_called()
                self.b.upgrade_button.show.assert_called_once_with()
                self.b.upgrade_button.reset_mock()
                with patch.object(os, "getuid", return_value=1000), patch.object(os, "geteuid", return_value=1000):
                    b.upgrade_garrett(b.upgrade_button)
                    b.upgrade_garrett(b.upgrade_button)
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
                self.assertIsNone(self.b.upgrade_offer)
                web.Gio.Subprocess.new.assert_not_called()

    def test_update_offer_expires_on_navigation(self):
        self.click_download()
        b = self.b
        b.site.get_main_resource.return_value = MagicMock()
        with patch.object(os, "getuid", return_value=1000), patch.object(os, "geteuid", return_value=1000):
            b.upgrade_garrett(b.upgrade_button)
        self.module.Gio.Subprocess.new.assert_not_called()

    def test_files_never_reach_download_history_or_asset_handling(self):
        b, web = self.b, self.module
        b.site, b.scope, b.enabled = MagicMock(), ("https", "example.org"), True
        b.clear_wait, b.image_response, b.history = MagicMock(), MagicMock(), MagicMock()
        for disposition, mime, supported in (
                ("attachment", "text/html", True),
                ('  AtTAchMent ; filename="page.html"', "text/html", True),
                ("inline, attachment", "text/html", True),
                ("unknown", "text/html", True),
                (None, "text/html", False),
                (None, "image/svg+xml", True),
                ("inline", "application/pdf", True),
                (None, "application/octet-stream", True),
                (None, None, True)):
            for local, main in ((False, True), (True, True), (False, False)):
                # Embedded resources have their own CSP, not the document type list.
                if not main and supported and disposition in (None, "inline"):
                    continue
                with self.subTest(header=disposition, mime=mime, local=local, main=main):
                    b.image_pack = ("pack",)
                    decision = MagicMock()
                    decision.is_main_frame_main_resource.return_value = main
                    decision.is_mime_type_supported.return_value = supported
                    response = decision.get_response()
                    response.get_uri.return_value = web.HOME if local else "https://example.org/"
                    response.get_http_headers().get_list.side_effect = {"Content-Disposition": disposition}.get
                    response.get_mime_type.return_value = mime
                    view = b.portal if local else b.site
                    b.decide(view, decision, web.WK.PolicyDecisionType.RESPONSE, local)
                    decision.ignore.assert_called_once_with()
                    decision.use.assert_not_called()
                    decision.download.assert_not_called()
        b.image_response.assert_not_called()
        b.history.received.assert_not_called()

    def test_policy_errors_and_unexpected_decisions_fail_closed(self):
        web = self.module
        for kind, handler in ((object(), MagicMock()), (web.WK.PolicyDecisionType.RESPONSE,
                              MagicMock(side_effect=ValueError("private details"))),
                              (web.WK.PolicyDecisionType.NAVIGATION_ACTION, MagicMock(return_value=False))):
            decision = MagicMock()
            with patch("builtins.print") as log:
                self.assertTrue(web.guarded_policy(MagicMock(), decision, kind, handler))
                self.assertNotIn("private details", str(log.call_args))
            decision.ignore.assert_called_once_with()
            decision.use.assert_not_called()

    def test_file_chooser_and_print_are_suppressed_in_all_remote_views(self):
        web = self.module
        for account, scripts in ((None, False), (None, True), (web.GARRETT, False), (web.DASH, True)):
            with self.subTest(account=account, scripts=scripts):
                web.WK.WebView.reset_mock()
                view = web.make_view(False, "socks5://127.0.0.1:1", scripts, account=account)
                handlers = {call.args[0]: call.args[1] for call in view.connect.call_args_list}
                request = MagicMock()
                self.assertTrue(handlers["run-file-chooser"](view, request))
                request.cancel.assert_called_once_with()
                self.assertTrue(handlers["print"](view, MagicMock()))
                self.assertIs(handlers["script-dialog"], web.suppress_dialog)
                web.WK.WebContext.return_value.connect.assert_any_call("download-started", web.block_download)
                view.drag_dest_unset.assert_called_once_with()
                view.drag_source_unset.assert_called_once_with()

    def test_grants_expire_on_host_scheme_session_and_text_mode_changes(self):
        b, web = self.b, self.module
        url = web.SEARCH_PAGE
        b.enabled, b.restart, b.site = True, MagicMock(), MagicMock()
        b.scope = web.site_key(url)
        for target in (url.replace("https:", "http:"), url.replace("https://", "https://other."),
                       "https://example.org/"):
            b.pending, b.scope = None, web.site_key(url)
            b.allow_scripts = b.third_party = True
            b.open(target, hops=1)
            self.assertFalse(b.allow_scripts or b.third_party or b.pool.submit.call_args.args[3])
        b.pending = None
        for control in ("allow_scripts", "reading", "new_session"):
            b.allow_scripts = b.third_party = True
            if control == "new_session":
                b.new_session()
            else:
                button = MagicMock()
                button.get_active.return_value = control == "reading"
                b.permission(control, button)
            self.assertFalse(b.allow_scripts or b.third_party)
        b.reading = False
        b.tabs = MagicMock(managed=True)
        b.permission("allow_scripts", MagicMock())
        self.assertFalse(b.allow_scripts)

    def test_committed_origin_must_match_the_route(self):
        web = self.module
        scope = ("https", "example.org")
        self.assertTrue(web.matches_site("https://example.org/a?q=1", scope))
        for uri in (None, "", "about:srcdoc", "file:///tmp/note", "data:text/plain,test",
                    "https://other.example.org/", "https://example.org:4040/", web.HOME):
            self.assertFalse(web.matches_site(uri, scope))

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
        future.result.return_value = (data, "Standard", None)
        gate.attach(page)
        gate.attach(second)
        gate.detach(page)
        self.assertEqual(submit.call_count, 1)
        with patch("appearance.read") as appearance_read:
            gate.result(future, (page,))
            page.gate_result.assert_not_called()
            second.gate_result.assert_not_called()
            self.assertEqual(submit.call_count, 2)
            gate.attach(fresh)
            gate.result(future, (second,))
            self.assertEqual(submit.call_count, 3)
            gate.result(future, (second, fresh))
            self.assertEqual(submit.call_count, 3)
            fresh.gate_result.assert_called_once_with(data, "Standard", None)
            appearance_read.assert_not_called()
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

    def test_only_an_explicit_waiting_tab_requests_a_gateway_wakeup(self):
        b = self.b
        with patch.object(self.module, "ThreadPoolExecutor"):
            gate = self.module.WindowGate()
        b.initial = None
        gate.attach(b)
        gate.pool.submit.assert_called_once_with(gate.snapshot, False)
        gate.pending = False
        b.chrome.gate = gate
        b.submit("example.org")
        gate.pool.submit.assert_called_with(gate.snapshot, True)
        b.cancel_initial()
        self.assertNotIn(b, gate.pages)
        b.gate_result(dict(web=True, waiting=False, generation=b.generation), "Standard")
        b.pool.submit.assert_not_called()
        self.assertFalse(b.enabled)

    def test_portal_queued_address_keeps_generation_check_on_wakeup(self):
        b = self.b
        b.submit("example.org")
        b.gate_result(dict(web=True, waiting=False, generation="b"*24), "Standard")
        b.pool.submit.assert_not_called()
        self.assertIsNone(b.initial)
        b.chrome.gate.detach.assert_called_with(b)

    def test_location_bursts_paint_once_and_do_not_clobber_typing(self):
        b = self.b
        b.site = site = MagicMock()
        b.entry.is_focus.return_value = False
        b.location_changed(site)
        b.location_changed(site)
        self.glib.idle_add.assert_called_once()
        site.get_uri.return_value = "https://example.org/last"
        b.entry.set_text.assert_not_called()
        self.assertFalse(b.flush_location(site))
        b.entry.set_text.assert_called_once_with("https://example.org/last")
        b.entry.set_text.reset_mock()
        b.entry.is_focus.return_value = True
        b.flush_location(site)
        b.entry.is_focus.return_value = False
        b.site = MagicMock()
        b.flush_location(site)
        b.entry.set_text.assert_not_called()

    def test_speed_panel_counts_wait_once_and_clears_timings_on_next_load(self):
        b = self.b
        b.timing_label = MagicMock()
        self.glib.get_monotonic_time.return_value = 2_000_000
        b.submit("example.org")
        b.route_details()
        b.timing_label.set_text.assert_called_with("Waiting for Tor access…")
        self.glib.get_monotonic_time.return_value = 3_200_000
        b.network(b.generation, True, False)
        self.assertIsNone(b.queued_at)
        self.assertEqual(b.clock_start, 2_000_000)
        b.site, b.scripts, b.pending = MagicMock(), True, None
        self.glib.get_monotonic_time.return_value = 3_500_000
        b.load("https://example.org/")
        b.first_document, b.page_finished = 4_000_000, 4_500_000
        b.route_details()
        label = b.timing_label.set_text.call_args.args[0]
        for marker in ("1.20 s", "1.50 s", "2.00 s", "2.50 s"):
            self.assertIn(marker, label)
        self.assertNotIn("example.org", label)
        self.glib.get_monotonic_time.return_value = 5_000_000
        b.load("https://example.org/next")
        self.assertEqual(b.elapsed(5_019_000), "19 ms")
        b.route_details()
        label = b.timing_label.set_text.call_args.args[0]
        self.assertNotIn("Route requested", label)
        self.assertNotIn("Sent to WebKit", label)
        self.assertNotIn("2.50 s", label)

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

    def test_hover_help_follows_only_the_active_window(self):
        feedback = self.module.feedback
        window = MagicMock()
        widget, tip = MagicMock(), MagicMock()
        widget.get_toplevel.return_value = window
        widget.get_state_flags.return_value = 0
        feedback.hint(widget, "Refresh (F5)")
        widget.get_accessible().set_description.assert_called_once_with("Refresh (F5)")
        popup, menu = MagicMock(), MagicMock()
        with patch.object(feedback, "Gtk") as gtk, patch.object(feedback, "GLib") as loop, \
                patch.object(feedback, "Gdk") as gdk, patch.object(feedback, "_expiry", None):
            gtk.Window = type(window)
            gtk.StateFlags.ACTIVE = 1
            popup.get_type_hint.return_value = gdk.WindowTypeHint.TOOLTIP
            menu.get_type_hint.return_value = gdk.WindowTypeHint.MENU
            with patch.object(gtk.Window, "list_toplevels", return_value=[popup, menu], create=True):
                window.is_active.return_value = False
                self.assertFalse(feedback._query(widget, 1, 2, False, tip))
                window.is_active.return_value = True
                widget.is_sensitive.return_value = False
                self.assertFalse(feedback._query(widget, 1, 2, False, tip))
                tip.set_text.assert_not_called()
                widget.is_sensitive.return_value = True
                self.assertTrue(feedback._query(widget, 1, 2, False, tip))
                tip.set_text.assert_called_with("Refresh (F5)")
                feedback.watch(window)
                handlers = dict(c.args for c in window.connect.call_args_list)
                self.assertFalse(handlers["focus-out-event"](window, None))
                loop.source_remove.assert_called_once_with(loop.timeout_add.return_value)
                popup.hide.assert_called_once()
                menu.hide.assert_not_called()
                self.assertTrue(feedback._query(widget, 1, 2, False, tip))
                self.assertFalse(loop.timeout_add.call_args.args[1]())
                self.assertEqual(popup.hide.call_count, 2)
                self.assertIsNone(feedback._expiry)

    def test_back_never_closes_the_site_or_returns_to_internets(self):
        b = self.b
        b.enabled = True
        b.site, b.home, b.open = MagicMock(), MagicMock(), MagicMock()
        b.site.can_go_back.return_value = False
        b.site.can_go_forward.return_value = False
        for field in ("back", "forward", "settings", "badge", "refresh"):
            setattr(b, field, MagicMock())
        b.loading = True
        self.module.Browser.update(b)
        b.back.set_sensitive.assert_called_with(False)
        b.forward.set_sensitive.assert_called_with(False)
        b.previous()
        b.next_page()
        b.open.assert_not_called()
        b.home.assert_not_called()
        b.history.past.append("https://previous.org/")
        b.site.can_go_back.return_value = True
        b.previous()
        b.site.go_back.assert_called_once()
        self.assertEqual(len(b.history.past), 1)

    def commit(self, view, uri, method="GET"):
        decision, item = MagicMock(), MagicMock()
        decision.get_request().get_http_method.return_value = method
        decision.get_response().get_uri.return_value = item.get_uri.return_value = uri
        view.get_back_forward_list().get_current_item.return_value = item
        self.b.history.received(decision)
        self.b.history.committed(view)
        return item

    def test_history_crosses_origins_in_order_without_retaining_a_view(self):
        b = self.b
        b.enabled = True
        b.site = first = MagicMock()
        b.scope = ("https", "one.org")
        a = self.commit(first, "https://one.org/a")
        z = self.commit(first, "https://one.org/z?q=books")
        first.get_back_forward_list().get_nth_item.side_effect = {-2:None, -1:a, 0:z}.get
        b.open("https://two.org/")
        self.assertEqual(list(b.history.past), ["https://one.org/a", "https://one.org/z?q=books"])
        b.history.release()
        self.assertFalse(b.history.items)
        b.site = second = MagicMock()
        b.open = MagicMock()
        b.site.can_go_back.return_value = False
        visit = self.commit(second, "https://two.org/")
        second.get_back_forward_list().get_nth_item.side_effect = {0:visit}.get
        b.previous()
        b.open.assert_called_once_with("https://one.org/z?q=books", travelling=True)
        self.assertEqual(list(b.history.future), ["https://two.org/"])
        b.site = None
        b.next_page()
        b.open.assert_called_with("https://two.org/", travelling=True)
        self.assertFalse(b.history.future)

    def test_restored_get_survives_site_change_but_does_not_authorize_a_form(self):
        history, view, url = self.b.history, MagicMock(), "https://one.org/a"
        view.get_uri.return_value = url
        item = self.commit(view, url)
        listing = view.get_back_forward_list()
        listing.get_nth_item.side_effect = {0: item}.get
        history.begin()
        history.committed(view)
        history.archive(view)
        self.assertEqual(list(history.past), [url])
        decision = MagicMock()
        decision.get_request().get_http_method.return_value = "POST"
        decision.get_response().get_uri.return_value = url
        history.received(decision)
        history.committed(view)
        self.assertNotIn(item, history.items)
        history.committed(view)
        self.assertNotIn(item, history.items)
        other = self.commit(view, url)
        view.get_uri.return_value = url + "?code=private"
        history.committed(view)
        self.assertNotIn(other, history.items)

    def test_history_drops_forms_credentials_and_new_branches(self):
        b = self.b
        b.site = view = MagicMock()
        records = [
            self.commit(view, "https://one.org/page", "POST"),
            self.commit(view, "https://one.org/login?code=private"),
            self.commit(view, "https://one.org/login#abc"),
            self.commit(view, "https://agent.garrettstimpson.ca/login/private"),
            self.commit(view, "https://one.org/page"),
        ]
        listing = view.get_back_forward_list()
        listing.get_nth_item.side_effect = dict(enumerate(records)).get
        b.history.archive(view, backward=True)
        self.assertEqual(list(b.history.future), ["https://one.org/page"])
        listing.get_nth_item.side_effect = {-1:records[0]}.get
        b.history_changed(listing, records[-1], [])
        self.assertFalse(b.history.future)
        for i in range(55):
            self.commit(view, "https://one.org/" + str(i))
        self.assertEqual(len(b.history.items), b.history.LIMIT)
        b.scripts, b.restart = True, MagicMock()
        b.history.past.append("https://one.org/")
        b.new_session()
        self.assertFalse(b.history.past or b.history.items or b.history.future)

    def test_keys_require_exact_top_level_provider_and_no_script_clipboard_access(self):
        actions = self.module.PrivateKeys
        base = "https://agent.garrettstimpson.ca/login/private"
        self.assertTrue(actions.trusted(base + "?return_to=%2Fdashboard"))
        for uri in (None, base + "#fragment", base + "/other", base.replace(".ca/", ".ca.evil.org/"),
                    base.replace("https:", "http:"), base.replace("agent.", "someone@agent.")):
            self.assertFalse(actions.trusted(uri))
        for _, _, script in actions.ACTIONS:
            js = actions.CHECK % script
            self.assertNotIn(".value", js)
            self.assertNotIn("textContent", js)
            self.assertNotIn("clipboard", js)

    def test_stop_control_is_on_toolbar_until_idle(self):
        b = self.b
        b.loading = False
        for field in ("back", "forward", "settings", "badge", "refresh"):
            setattr(b, field, MagicMock())
        b.pending = MagicMock()
        self.module.Browser.update(b)
        self.assertTrue(b.loading)
        b.refresh.get_accessible().set_name.assert_called_with("Stop (Esc)")
        b.pending = None
        self.module.Browser.update(b)
        self.assertFalse(b.loading)
        b.refresh.get_accessible().set_name.assert_called_with("Reload (Ctrl+R)")
        b.entry.set_progress_fraction.assert_called_with(0)

    def test_background_page_cannot_reopen_a_discarded_tab(self):
        b = self.b
        b.tabs = MagicMock()
        b.site, b.enabled = MagicMock(), True
        b.new_tab(MagicMock(), "https://example.org")
        b.tabs.add.assert_not_called()
        b.new_tab(b.site, "https://example.org")
        b.tabs.add.assert_called_once_with("https://example.org", source=b)

    def test_garrett_verification_uses_the_account_lease_without_waiting_for_a_ready_byte(self):
        b, web = self.b, self.module
        b.enabled = True
        b.attach = MagicMock()
        owner, worker = MagicMock(), b.pool.submit.return_value
        worker.result.return_value = owner, "local-test-proxy"
        url = "https://" + web.GARRETT + "/login/private"
        b.scope = web.site_key(url)
        b.allow_scripts = b.third_party = True
        b.open(url)
        b.pool.submit.assert_called_once_with(web.site_route, b.generation, web.GARRETT, False, account=True)
        worker.add_done_callback.call_args.args[0](worker)
        ready, *args = self.glib.idle_add.call_args.args
        ready(*args)
        b.site.load_uri.assert_called_once_with(url)
        owner.recv.assert_not_called()
        self.assertIsNone(b.preparing)
        self.assertIsNone(b.pending)
        b.open("https://" + web.GARRETT + "/")
        b.pool.submit.assert_called_with(web.site_route, b.generation, web.GARRETT, True, 443, confirm=False)

    def test_verification_subframes_cannot_replace_the_main_document(self):
        b, web = self.b, self.module
        b.site = MagicMock()
        b.scope = ("https", web.GARRETT)
        b.enabled = b.scripts = True
        b.upgrade_requested = MagicMock(return_value=False)
        b.site.get_uri.return_value = "https://" + web.GARRETT + "/login"
        b.image_pack = None
        for uri in ("about:blank", "about:srcdoc"):
            for user, redirect, third in ((False, False, True), (True, False, True),
                                         (False, True, True), (False, False, False)):
                decision = MagicMock()
                nav = decision.get_navigation_action.return_value
                nav.get_request.return_value.get_uri.return_value = uri
                nav.is_user_gesture.return_value = user
                nav.is_redirect.return_value = redirect
                b.third_party = third
                b.decide(b.site, decision, web.WK.PolicyDecisionType.NAVIGATION_ACTION, False)
                self.assertEqual(decision.use.called, third and not user and not redirect)
            decision = MagicMock()
            decision.get_response.return_value.get_uri.return_value = uri
            decision.get_response.return_value.get_mime_type.return_value = "text/html"
            decision.get_response.return_value.get_http_headers.return_value = None
            decision.is_main_frame_main_resource.return_value = True
            b.decide(b.site, decision, web.WK.PolicyDecisionType.RESPONSE, False)
            decision.ignore.assert_called_once_with()

    def test_connection_notice_only_fills_a_blank_wait_and_never_steals_focus(self):
        b = self.b
        b.wait_box, b.wait_text, b.excerpt = MagicMock(), MagicMock(), MagicMock()
        b.enabled = True
        b.open("https://www.debian.org/")
        self.glib.timeout_add.assert_called_with(1200, b.show_wait)
        b.wait_box.show.assert_not_called()
        b.wait_box.get_visible.return_value = False
        self.assertFalse(b.show_wait())
        b.wait_box.show.assert_called_once()
        b.wait_box.grab_focus.assert_not_called()
        b.wait_box.get_visible.return_value = True
        self.assertFalse(b.show_wait())
        b.wait_box.get_visible.return_value = False
        b.first_document = 123
        self.assertFalse(b.show_wait())
        b.wait_box.show.assert_called_once()
        b.wait_source = 45
        b.clear_wait()
        self.glib.source_remove.assert_called_with(45)
        self.assertIsNone(b.wait_source)
        b.wait_box.hide.assert_called_once()

    def test_skip_images_keeps_the_tor_route_and_does_not_restart_webkit(self):
        b = self.b
        b.enabled = True
        b.pictures = MagicMock()
        b.wait_box = MagicMock()
        b.restart = MagicMock()
        b.open("https://www.debian.org/")
        b.site = MagicMock()
        b.site.get_opacity.return_value = 0
        owner = b.pending
        b.toggle_wait_images(b.wait_images)
        b.pictures.set_active.assert_called_once_with(False)
        for value in (False, True):
            b.pictures.get_active.return_value = value
            b.images_changed(b.pictures)
            b.site.get_settings().set_auto_load_images.assert_called_with(value)
            self.assertEqual(b.images, value)
            self.assertIs(owner, b.pending)
            b.restart.assert_not_called()
        b.first_document = 123
        b.toggle_wait_images(b.wait_images)
        b.pictures.set_active.assert_called_once_with(False)

    def test_live_history_is_only_for_regular_site_views(self):
        b, web = self.b, self.module
        b.scope, b.scripts, b.image_pack = ("https", "www.debian.org"), True, None
        self.assertTrue(b.allow_restore())
        for field, new in (("scope", None), ("scope", ("https", web.GARRETT)),
                           ("scope", ("https", web.DASH)), ("scripts", False),
                           ("reading", True), ("image_pack", ("pack",)), ("account_route", True),
                           ("tabs", MagicMock(managed=True))):
            with self.subTest(field=field), patch.object(b, field, new):
                self.assertFalse(b.allow_restore())

    def test_sensitive_responses_disable_live_history_until_the_view_is_destroyed(self):
        b, web = self.b, self.module
        b.site, b.image_pack = MagicMock(), None
        b.scope, b.enabled = ("https", "www.debian.org"), True
        kind = web.WK.PolicyDecisionType.RESPONSE
        change = b.site.get_settings().set_enable_page_cache
        for method, query, code, cache, allowed in (
                ("GET", "", 200, "private, max-age=0, must-revalidate", True),
                ("POST", "", 200, "", False),
                ("GET", "?code=123", 200, "", False),
                ("GET", "", 403, "", False),
                ("GET", "", 200, "private, NO-STORE", False),
                ("GET", "", 200, "no-cache", False),
                ("GET", "", 200, "public", True)):
            with self.subTest(method=method, query=query, status=code, cache=cache):
                decision = MagicMock()
                decision.get_request().get_http_method.return_value = method
                response = decision.get_response()
                response.get_uri.return_value = "https://www.debian.org/" + query
                response.get_status_code.return_value = code
                response.get_mime_type.return_value = "text/html"
                response.get_http_headers().get_list.side_effect = {"Cache-Control": cache}.get
                change.reset_mock()
                self.assertTrue(b.decide(b.site, decision, kind, False))
                decision.use.assert_called_once_with()
                if allowed:
                    change.assert_not_called()
                else:
                    change.assert_called_once_with(False)

    def test_enter_does_not_restart_a_submitted_get_before_commit(self):
        for target in ("https://www.debian.org/", self.module.SEARCH_PAGE):
            with self.subTest(target=target):
                b = self.b
                b.pending = b.site = b.requested = None
                b.submitted_get = False
                b.enabled = True
                b.pool.submit.reset_mock()
                b.open(target)
                b.open(target)
                b.pool.submit.assert_called_once()
                b.pending, b.site = None, MagicMock()
                b.scope, b.scripts = self.module.site_key(target), False
                b.load(target)
                b.open(target)
                b.site.load_uri.assert_called_once_with(target)
                b.site.is_loading.return_value = False
                b.open(target)
                self.assertEqual(b.site.load_uri.call_count, 2)
                b.open(target, reset=True)
                self.assertEqual(b.pool.submit.call_count, 2)

    def test_only_last_submitted_path_uses_the_pending_onion_connection(self):
        b, site = self.b, self.module.SEARCH_PAGE
        b.enabled = True
        b.attach, b.clear_wait = MagicMock(), MagicMock()
        owner, worker = MagicMock(), b.pool.submit.return_value
        worker.result.return_value = owner, "local-test-proxy"
        b.open(site)
        b.open(site)
        b.open(site + "?q=first")
        worker.add_done_callback.call_args.args[0](worker)
        ready, *args = self.glib.idle_add.call_args.args
        ready(*args)
        b.open(site + "?q=last")
        b.open(site + "?q=last")
        b.pool.submit.assert_called_once_with(
            self.module.site_route, b.generation, self.module.site_key(site)[1], False, 443, confirm=False)
        b.drop_site.assert_called_once()
        b.site.load_uri.assert_not_called()
        b.entry.is_focus.return_value = True
        b.entry.get_text.return_value = "unsubmitted"
        owner.recv.return_value = b"R"
        self.assertTrue(b.revoked())
        b.site.load_uri.assert_called_once_with(site + "?q=last")
        self.assertIsNone(b.pending_key)
        self.assertIsNone(b.preparing)

    def test_pending_onion_is_bound_to_one_origin_session_and_policy(self):
        b, site = self.b, self.module.SEARCH_PAGE
        b.enabled = True
        subdomain = site.replace("https://", "https://other.")
        for target, flags in ((subdomain, {}), (site.replace("https:", "http:"), {}),
                              (site, {"hops": 1}), (site, {"reset": True}),
                              ("https://www.debian.org/", {})):
            b.pending = None
            b.pool.submit.reset_mock()
            b.open(site)
            b.open(target, **flags)
            self.assertEqual(b.pool.submit.call_count, 2)
        for field, new in (("generation", "b" * 24), ("third_party", True), ("allow_scripts", True),
                           ("reading", True), ("tabs", MagicMock(managed=True))):
            b.pending = None
            b.pool.submit.reset_mock()
            b.open(site)
            with patch.object(b, field, new):
                b.open(site)
            self.assertEqual(b.pool.submit.call_count, 2)

    def test_stop_and_network_switch_discard_pending_onion_destination(self):
        b, site = self.b, self.module.SEARCH_PAGE
        del b.drop_site
        b.clear_wait, b.hide_find, b.timing, b.options = (MagicMock() for _ in range(4))
        b.watch = b.owner = None
        b.enabled = True
        b.attach = MagicMock()
        b.open(site)
        worker = b.pending
        worker.cancelled.return_value = False
        worker.exception.return_value = None
        owner = MagicMock()
        worker.result.return_value = owner, "local-test-proxy"
        b.stop()
        worker.cancel.assert_called_once()
        self.assertIsNone(b.pending_key)
        self.assertIsNone(b.preparing)
        b.ready(worker, self.module.site_key(site), True)
        owner.close.assert_called_once()
        b.attach.assert_not_called()
        b.pool.submit.return_value = MagicMock()
        b.open(site)
        next_owner = MagicMock()
        b.pending.result.return_value = next_owner, "local-test-proxy"
        b.ready(b.pending, self.module.site_key(site), True)
        b.open(site + "?q=last")
        b.network("b" * 24, True, False)
        self.assertIsNone(b.preparing)
        self.assertIsNone(b.pending_key)
        self.assertIsNone(b.pending)
        next_owner.close.assert_called_once()
        b.attach.return_value.load_uri.assert_not_called()

    def test_only_script_enabled_ordinary_onion_warms_empty_renderer(self):
        b = self.b
        for host, scripts, managed, warm in (
                ("example.org", True, False, False), ("test.onion", False, False, False),
                ("test.onion", True, True, False), ("test.onion", True, False, True)):
            b.attach, b.pending, b.tabs = MagicMock(), MagicMock(), MagicMock(managed=managed)
            b.pending.result.return_value = MagicMock(), "test-proxy"
            b.ready(b.pending, ("https", host), scripts)
            view = b.attach.return_value
            view.load_uri.assert_not_called()
            self.assertEqual(view.evaluate_javascript.called, warm)
            if warm:
                view.evaluate_javascript.assert_called_once_with(
                    "void 0", -1, "MeshTorWarm", None, None, None, None)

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
        b.open.assert_called_once_with(b.requested, reset=True)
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
        b.pool.submit.assert_called_once_with(self.module.site_route, "a" * 24, "www.debian.org", False, 443, confirm=False)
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
        b.pool.submit.assert_called_once_with(self.module.site_route, b.generation, "example.org", False, 443, confirm=False)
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
        b.pool.submit.assert_called_once_with(self.module.site_route, b.generation, "example.org", False, 443, confirm=False)
