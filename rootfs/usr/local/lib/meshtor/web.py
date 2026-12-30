"""A local start page and one disposable site view. No browser profile on disk."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import subprocess

# Use software rendering on machines without accelerated graphics. Leave
# WebKit's process sandbox enabled, including inside VMs.
os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"
os.environ["TZ"] = "UTC"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2 as WK
from destinations import HOME, address, portal_address, site_key, site_policy, site_route, viewport

GLib.set_prgname("MeshTorWeb")


# Native WebKit feature flags. Keep page JavaScript out of the protection layer.
BLOCKED_FEATURES = frozenset("""
    ShouldAllowUserInstalledFonts LinkPrefetch LinkPreconnect LinkPreconnectEarlyHints
    SpeculationRulesPrefetch BeaconAPI PrivateClickMeasurement PrivateTokenUsageByThirdParty
    Gamepads GamepadVibrationActuator GeolocationAPI ScreenCapture Notifications
    ServiceWorkers ServiceWorkerNavigationPreload SharedWorker OffscreenCanvas
    OffscreenCanvasInWorkers StorageAccessAPI BroadcastChannel MediaCapabilities
    MediaDevices MediaRecorder ScreenWakeLockAPI WebShare WebGPU WebGL WebAudio
    SpeechSynthesisAPI AsyncClipboardAPI WebSocket IndexedDBAPI CacheAPI Databases
    EventTiming WebCodecsAudio WebCodecsVideo WebCodecsAV1 WebCodecsHEVC
    WebLocksAPI PointerLock CookieStoreAPI DirectoryUpload PDFJSViewer
""".split())


# Applied to top-level documents in Text mode only. The page cannot supply
# fonts or stylesheets, run code, fetch inline images or submit a form.
READ_CSS = """
html, body { color: #efe9df; background: #131216; font: 18px/1.6 sans-serif; }
body { margin: 1.75rem auto; max-width: 72ch; padding: 0 1.25rem; overflow-wrap: anywhere; }
h1, h2, h3 { line-height: 1.2; }
a:link, a:visited { color: #ffad78; }
a:focus { outline: 3px solid #95f8da; outline-offset: 2px; }
svg, video, audio, canvas, iframe, [hidden], img[alt=""], img:not([alt]) { display: none !important; }
img { width: auto !important; height: auto !important; max-width: 100% !important; }
input[type="radio"], input[type="checkbox"], input[type="submit"] { display: none !important; }
form input, form button, form textarea, form select { display: none !important; }
pre, code { white-space: pre-wrap; }
table { display: block; overflow: auto; }
blockquote { border-inline-start: .25rem solid #ff8039; margin: 1rem 0; padding-inline-start: 1rem; }
"""


def make_view(local, proxy_uri=None, scripts=False, reading=False):
    if not local and not proxy_uri:
        raise RuntimeError("No private site route")
    # Never share the portal's loopback exception, renderer or script bridge.
    manager = WK.WebsiteDataManager.new_ephemeral()
    context = WK.WebContext(website_data_manager=manager, time_zone_override="UTC")
    context.set_sandbox_enabled(True)
    if not context.get_sandbox_enabled() or not context.is_ephemeral():
        raise RuntimeError("Private browsing unavailable")
    context.set_cache_model(WK.CacheModel.DOCUMENT_VIEWER if local else WK.CacheModel.DOCUMENT_BROWSER)
    context.set_preferred_languages(["en-US", "en"])
    context.set_spell_checking_enabled(False)
    proxy = (WK.NetworkProxySettings.new("http://127.0.0.1:1", ["127.0.0.1:9173"])
             if local else WK.NetworkProxySettings.new(proxy_uri, []))
    manager.set_network_proxy_settings(WK.NetworkProxyMode.CUSTOM, proxy)
    manager.set_tls_errors_policy(WK.TLSErrorsPolicy.FAIL)
    manager.set_persistent_credential_storage_enabled(False)
    manager.set_itp_enabled(True)
    context.get_cookie_manager().set_accept_policy(WK.CookieAcceptPolicy.NO_THIRD_PARTY)
    settings = WK.Settings()
    settings.set_hardware_acceleration_policy(WK.HardwareAccelerationPolicy.NEVER)
    settings.set_enable_webgl(False)
    settings.set_enable_webrtc(False)
    settings.set_enable_media_stream(False)
    settings.set_enable_media(False)
    settings.set_enable_webaudio(False)
    settings.set_enable_page_cache(False)
    settings.set_allow_file_access_from_file_urls(False)
    settings.set_allow_universal_access_from_file_urls(False)
    settings.set_javascript_can_open_windows_automatically(False)
    settings.set_javascript_can_access_clipboard(False)
    if local:
        view = WK.WebView(web_context=context, settings=settings)
        color = Gdk.RGBA()
        color.parse("#100b0b")
        view.set_background_color(color)
    else:
        settings.set_enable_javascript(scripts)
        settings.set_enable_javascript_markup(scripts)
        settings.set_enable_html5_local_storage(scripts)
        settings.set_enable_media(scripts)
        settings.set_enable_media_capabilities(False)
        settings.set_media_playback_requires_user_gesture(True)
        settings.set_enable_encrypted_media(False)
        settings.set_enable_fullscreen(False)
        features = WK.Settings.get_all_features()
        for i in range(features.get_length()):
            feature = features.get(i)
            if feature.get_identifier() in BLOCKED_FEATURES:
                settings.set_feature_enabled(feature, False)
        view = WK.WebView(web_context=context, settings=settings,
                          default_content_security_policy=site_policy(scripts, reading))
        if reading:
            sheet = WK.UserStyleSheet.new(READ_CSS, WK.UserContentInjectedFrames.TOP_FRAME,
                                          WK.UserStyleLevel.USER, None, None)
            view.get_user_content_manager().add_style_sheet(sheet)

    def deny(_, request):
        request.deny()
        return True

    def cancel(_, request):
        request.cancel()
        return True

    view.connect("permission-request", deny)
    view.connect("authenticate", cancel)
    view.connect("context-menu", lambda *_: True)
    return view


class Browser:
    def __init__(self, initial):
        self.generation = None
        self.enabled = False
        self.waiting = False
        self.initial = self.initial_timer = None
        self.site = None
        self.scope = self.owner = self.watch = self.pending = None
        self.scripts = False
        self.images = False
        self.reading = False
        self.hops = 0
        self.requested = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.palette = None
        self.window = Gtk.Window(title="MeshTor Web")
        self.window.set_default_size(1000, 660)
        self.window.maximize()
        self.window.connect("destroy", self.close)
        self.window.connect("key-press-event", self.keys)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.window.add(box)
        bar = Gtk.Box(spacing=5, name="toolbar")
        box.pack_start(bar, False, False, 0)
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css, 700)
        self.style("0rcus")

        def button(icon, title, action):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.SMALL_TOOLBAR)
            b.get_accessible().set_name(title)
            b.set_tooltip_text(title)
            b.connect("clicked", lambda _: action())
            bar.pack_start(b, False, False, 0)
            return b

        self.back = button("go-previous-symbolic", "Back", self.previous)
        self.forward = button("go-next-symbolic", "Forward", lambda: self.current().go_forward())
        button("view-refresh-symbolic", "Reload (Ctrl+R)", self.reload)
        button("go-home-symbolic", "Internets · close site (Alt+Home)", self.home)
        self.entry = Gtk.Entry()
        self.entry.get_accessible().set_name("Address, Ctrl+L")
        self.entry.set_width_chars(12)
        self.entry.set_placeholder_text("Enter an HTTPS or .onion address")
        self.entry.connect("activate", lambda e: self.submit(e.get_text()))
        self.entry.connect("changed", self.cancel_initial)
        bar.pack_start(self.entry, True, True, 2)
        self.spinner = Gtk.Spinner()
        bar.pack_start(self.spinner, False, False, 0)
        self.cancel = Gtk.Button(label="Cancel")
        self.cancel.set_no_show_all(True)
        self.cancel.connect("clicked", lambda _: self.home())
        bar.pack_start(self.cancel, False, False, 0)
        self.reader = Gtk.ToggleButton(label="Text only")
        self.reader.set_tooltip_text("Use local formatting and disable site styles, images, scripts and forms. Changing mode reloads this page. Ctrl+Shift+R")
        self.reader.connect("toggled", self.reading_changed)
        bar.pack_start(self.reader, False, False, 0)
        self.pictures = Gtk.Button(label="Load images")
        self.pictures.set_no_show_all(True)
        self.pictures.connect("clicked", lambda _: self.show_images())
        self.pictures.set_tooltip_text("Load permitted images for this site only (Ctrl+I)")
        bar.pack_start(self.pictures, False, False, 0)
        self.shield = Gtk.Button(label="Scripts off")
        self.shield.set_tooltip_text("Privacy for this site")
        self.shield.connect("clicked", lambda _: self.options.popup())
        self.shield.set_no_show_all(True)
        self.shield.set_name("shield")
        bar.pack_start(self.shield, False, False, 0)
        self.options = Gtk.Popover.new(self.shield)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        self.options.add(panel)
        self.summary = Gtk.Label(xalign=0, wrap=True, max_width_chars=38)
        panel.pack_start(self.summary, False, False, 0)
        self.toggle = Gtk.Button()
        self.toggle.connect("clicked", lambda _: self.restart(not self.scripts))
        panel.pack_start(self.toggle, False, False, 0)
        fresh = Gtk.Button(label="New private session")
        fresh.set_tooltip_text("Clear site data, disable scripts and request a new Tor isolation group")
        fresh.connect("clicked", lambda _: self.restart(False))
        panel.pack_start(fresh, False, False, 0)
        panel.show_all()
        self.badge = Gtk.Label(label="LOCAL", name="route")
        bar.pack_start(self.badge, False, False, 8)
        button("edit-find-symbolic", "Find on page (Ctrl+F)", self.show_find)
        self.find_bar = Gtk.Box(name="toolbar", spacing=6)
        box.pack_start(self.find_bar, False, False, 0)
        self.find = Gtk.SearchEntry()
        self.find.get_accessible().set_name("Find on page")
        self.find.set_placeholder_text("Find on this page")
        self.find.connect("search-changed", self.search)
        self.find.connect("stop-search", lambda *_: self.hide_find())
        self.find.connect("activate", lambda *_: self.current().get_find_controller().search_next())
        self.find_bar.pack_start(self.find, True, True, 0)
        self.matches = Gtk.Label()
        self.find_bar.pack_start(self.matches, False, False, 6)
        for title, action in (("Previous", lambda: self.current().get_find_controller().search_previous()),
                              ("Next", lambda: self.current().get_find_controller().search_next()),
                              ("Close", self.hide_find)):
            item = Gtk.Button(label=title)
            item.connect("clicked", lambda _, fn=action: fn())
            self.find_bar.pack_start(item, False, False, 0)
        self.find_bar.show_all()
        self.find_bar.set_no_show_all(True)
        self.find_bar.hide()
        self.notice = Gtk.Label(name="notice", wrap=True)
        self.notice.set_no_show_all(True)
        box.pack_start(self.notice, False, False, 0)
        # Keep feedback out of the site's size calculation. A slow connection
        # must not change the letterbox or move a target under the pointer.
        stage = Gtk.Overlay()
        box.pack_start(stage, True, True, 0)
        self.views = Gtk.Stack()
        stage.add(self.views)
        self.wait_timer = None
        self.wait_box = Gtk.Box(name="waiting", spacing=16, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.wait_text = Gtk.Label()
        self.wait_box.pack_start(self.wait_text, False, False, 0)
        stop = Gtk.Button(label="Stop")
        stop.connect("clicked", lambda _: self.stop())
        self.wait_box.pack_start(stop, False, False, 0)
        stage.add_overlay(self.wait_box)
        self.wait_box.show_all()
        self.wait_box.set_no_show_all(True)
        self.wait_box.hide()
        self.portal = self.attach(True)
        self.outside = Gtk.Overlay()
        self.outside.add(Gtk.DrawingArea(name="shade"))
        self.outside.connect("get-child-position", self.position)
        self.views.add(self.outside)
        manager = self.portal.get_user_content_manager()
        manager.connect("script-message-received::mesh", self.message)
        manager.register_script_message_handler("mesh")
        self.window.show_all()
        self.update()
        if initial and initial != HOME:
            self.hold(initial)
        self.portal.load_uri(HOME)

    def style(self, theme):
        if self.palette == theme:
            return
        self.palette = theme
        icon = "meshtor-standard" if theme == "Standard" else "meshtor"
        self.window.set_icon_from_file(f"/usr/share/pixmaps/{icon}.png")
        bg, fg, line, panel = (("#081622", "#76f2c7", "#20394a", "#112331")
                               if theme == "Standard" else
                               ("#100b0b", "#ff792e", "#442922", "#211516"))
        self.css.load_from_data(f"""
            #toolbar {{ padding: 6px 10px; background: {bg}; border-bottom: 1px solid {line}; }}
            #toolbar button {{ background: transparent; color: #eee9e7; border: 0; box-shadow: none; }}
            #toolbar button:hover {{ background: {panel}; color: {fg}; }}
            #toolbar button:checked {{ background: {fg}; color: {bg}; }}
            #toolbar button:disabled {{ color: #aa9b98; }}
            #toolbar entry {{ background: {panel}; color: #f4f1ee; border: 1px solid {line}; }}
            #toolbar entry:focus {{ border-color: {fg}; }}
            #shade {{ background: {bg}; }}
            #waiting {{ padding: 12px 16px; border-radius: 6px; color: #f4f1ee; background: {panel}; border: 1px solid {line}; }}
            #waiting button {{ background: {bg}; color: {fg}; border: 1px solid {line}; }}
            #waiting button:hover {{ border-color: {fg}; }}
            #toolbar #shield {{ border: 1px solid {line}; background: {panel}; color: {fg}; }}
            #toolbar #shield:hover {{ border-color: {fg}; }}
            #toolbar spinner {{ color: {fg}; }}
            #route {{ color: {fg}; font: bold 13px 'Rajdhani'; }}
            #notice {{ padding: 7px; background: {panel}; color: #ffcf97; }}
        """.encode())

    @staticmethod
    def position(area, child, allocation):
        width, height = area.get_allocated_width(), area.get_allocated_height()
        w, h = viewport(width, height)
        allocation.x, allocation.y = (width - w) // 2, (height - h) // 2
        allocation.width, allocation.height = w, h
        return True

    def attach(self, local, proxy=None):
        view = make_view(local, proxy, self.scripts, not local and self.reading)
        if not local:
            view.get_settings().set_auto_load_images(self.images)
        controller = view.get_find_controller()
        controller.connect("found-text", self.found)
        controller.connect("failed-to-find-text", lambda ctrl: self.found(ctrl, 0))
        view.connect("decide-policy", self.decide, local)
        view.connect("load-failed", self.failed)
        view.connect("load-changed", self.changed)
        view.connect("web-process-terminated", self.crashed)
        view.connect("notify::uri", lambda *_: self.update())
        view.connect("notify::is-loading", lambda *_: self.update())
        view.connect("notify::estimated-load-progress", self.progress)
        view.get_context().connect("download-started", self.download)
        if local:
            self.views.add(view)
        else:
            self.outside.add_overlay(view)
        view.show()
        return view

    def reading_changed(self, button):
        self.reading = button.get_active()
        if self.site:
            self.restart(False)
        elif self.pending:
            self.home()

    def show_images(self):
        if self.site and not self.reading and not self.images:
            self.images = True
            self.site.get_settings().set_auto_load_images(True)
            self.update()

    def show_find(self):
        if not self.pending:
            self.find_bar.show()
            self.find.grab_focus()
            self.find.select_region(0, -1)

    def hide_find(self):
        if self.find_bar.get_visible():
            self.find_bar.hide()
            self.current().get_find_controller().search_finish()
            self.find.set_text("")
            self.matches.set_text("")
            self.current().grab_focus()

    def search(self, entry):
        if not self.find_bar.get_visible():
            return
        controller = self.current().get_find_controller()
        if entry.get_text():
            controller.search(entry.get_text(), WK.FindOptions.CASE_INSENSITIVE |
                              WK.FindOptions.WRAP_AROUND, 999)
        else:
            controller.search_finish()
            self.matches.set_text("")

    def found(self, controller, count):
        if (self.find_bar.get_visible() and self.find.get_text()
                and controller == self.current().get_find_controller()):
            self.matches.set_text("999+" if count > 999 else str(count) if count else "No matches")

    def tell(self, message=""):
        self.notice.set_text(message)
        self.notice.set_visible(bool(message))

    def message(self, _, result):
        if not portal_address(self.portal.get_uri()):
            return
        data = json.loads(result.get_js_value().to_string())
        if "visit" in data:
            if self.generation and data.get("generation") == self.generation:
                self.submit(data["visit"])
            return
        self.style(data["theme"])
        self.network(data["generation"], data["web"] is True, data.get("waiting") is True)

    def network(self, generation, enabled, waiting):
        changed = self.generation is not None and self.generation != generation
        self.generation = generation
        self.enabled, self.waiting = enabled, waiting and not enabled
        if (self.site or self.pending) and (changed or not enabled):
            self.home()
            self.tell("Site closed because the Internet or its web access changed.")
        elif self.initial:
            if changed or not (enabled or waiting):
                self.home()
                self.tell("Request canceled. Check this Internet’s web access.")
            elif enabled:
                self.open(self.initial)

    def submit(self, text):
        # Only explicit submissions can wait. Never repeat a redirect, form or retry.
        if self.waiting and self.generation and not (self.site or self.pending) and text != HOME:
            self.hold(text)
        else:
            self.open(text)

    def hold(self, text):
        self.cancel_initial()
        try:
            target = address(text, typed=True)
        except ValueError as error:
            self.tell(str(error))
            return
        self.entry.set_text(target)
        self.entry.set_position(0)
        self.initial = target
        self.initial_timer = GLib.timeout_add(45000, self.expire_initial)
        self.cancel.show()
        self.spinner.start()
        self.tell("Waiting for Tor. This page will open once connected. Press Esc to cancel.")

    def cancel_initial(self, *_):
        if self.initial is None:
            return
        self.initial = None
        if self.initial_timer is not None:
            GLib.source_remove(self.initial_timer)
            self.initial_timer = None
        self.cancel.hide()
        self.spinner.stop()
        self.tell()

    def expire_initial(self):
        self.initial_timer = None
        if self.initial:
            self.cancel_initial()
            self.tell("Tor is still connecting. Press Enter in the address bar to try again.")
        return False

    def decide(self, view, decision, kind, local):
        if not local and view != self.site:
            decision.ignore()
            return True
        if kind == WK.PolicyDecisionType.RESPONSE:
            if not local and not decision.is_mime_type_supported():
                decision.download()
                return True
            return False
        action = decision.get_navigation_action()
        request = action.get_request()
        uri = request.get_uri()
        popup = kind == WK.PolicyDecisionType.NEW_WINDOW_ACTION
        if local:
            if not popup and portal_address(uri):
                decision.use()
            else:
                decision.ignore()
            return True
        try:
            scope = site_key(uri)
        except ValueError:
            decision.ignore()
            self.tell("Blocked this destination. Use HTTPS or a valid .onion address.")
            return True
        if not self.enabled or (popup and not action.is_user_gesture()):
            decision.ignore()
        elif scope == self.scope and not popup:
            decision.use()
        else:
            # Never replay a form body, Referer or site headers into a new group.
            decision.ignore()
            if request.get_http_method() != "GET" or not (action.is_user_gesture() or action.is_redirect()):
                self.tell("Blocked an automatic site change. Open the destination from the address bar.")
            elif self.hops >= 8 and not action.is_user_gesture():
                self.tell("Too many redirects. Try a direct address.")
            else:
                hops = 0 if action.is_user_gesture() else self.hops + 1
                GLib.idle_add(self.follow, view, uri, hops)
        return True

    def follow(self, view, target, hops):
        if view == self.site:
            self.open(target, hops=hops)
        return False

    def open(self, text, *, reset=False, scripts=False, hops=0):
        self.cancel_initial()
        if text == HOME:
            return self.home()
        try:
            target = address(text, typed=True)
            scope = site_key(target)
        except ValueError as error:
            self.tell(str(error))
            return
        if not self.enabled:
            self.tell("Web access is off or Tor is connecting. Check the status in Internets.")
            return
        self.hops = hops
        self.tell()
        if self.site and self.scope == scope and not reset:
            self.load(target)
            return
        self.drop_site()
        self.entry.set_text(target)
        self.entry.set_position(0)
        self.views.set_visible_child(self.outside)
        scripts = scripts and not self.reading
        self.pending = self.pool.submit(site_route, self.generation, scope[1], scripts)
        self.update()
        self.pending.add_done_callback(
            lambda result: GLib.idle_add(self.ready, result, target, scope, scripts))

    def ready(self, result, target, scope, scripts):
        if result != self.pending:
            if not result.cancelled() and not result.exception():
                result.result()[0].close()
            return False
        self.pending = None
        try:
            self.owner, proxy = result.result()
            self.watch = GLib.io_add_watch(
                self.owner.fileno(), GLib.PRIORITY_DEFAULT,
                GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self.revoked)
            self.scope, self.scripts = scope, scripts
            self.site = self.attach(False, proxy)
        except (OSError, RuntimeError, ValueError):
            self.home()
            self.tell("A private Tor connection is unavailable. Check Internets and try again.")
            return False
        self.shield.set_label("Scripts on" if scripts else "Scripts off")
        self.summary.set_text(
            ("Scripts and third-party HTTPS resources can identify you on this site. "
             if scripts else "Scripts, third-party resources and web fonts are blocked. "
             "Allow scripts and third-party HTTPS resources only if needed. They can identify you. ")
            + "Changing modes clears this session and reloads the page. Other sites start with scripts off.")
        self.toggle.set_label("Turn scripts off" if scripts else "Allow scripts for this site")
        self.load(target)
        return False

    def load(self, target):
        self.requested = target
        self.site.grab_focus()
        self.entry.set_text(target)
        self.entry.set_position(0)
        self.site.load_uri(target)
        self.update()

    def restart(self, scripts):
        self.options.popdown()
        if self.site:
            self.open(self.site.get_uri() or self.requested, reset=True, scripts=scripts)

    def revoked(self, *_):
        self.watch = None
        self.home()
        self.tell("Site closed. The Internet or its Tor connection changed.")
        return False

    def show_wait(self):
        self.wait_timer = None
        if self.site and self.site.is_loading():
            onion = self.scope[1].endswith(".onion")
            self.wait_text.set_text("Connecting to the onion service…" if onion else "Connecting through Tor…")
            self.wait_box.show()
        return False

    def clear_wait(self):
        if self.wait_timer is not None:
            GLib.source_remove(self.wait_timer)
            self.wait_timer = None
        self.wait_box.hide()

    def stop(self):
        self.clear_wait()
        if self.site:
            self.site.stop_loading()
            self.tell("Stopped. Press Ctrl+R to retry or Alt+Home for Internets.")

    def drop_site(self):
        self.hide_find()
        self.images = False
        self.clear_wait()
        self.options.popdown()
        if self.pending:
            self.pending.cancel()
            self.pending = None
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.owner:
            self.owner.close()
            self.owner = None
        if self.site:
            old, self.site = self.site, None
            old.stop_loading()
            old.destroy()
        self.scripts, self.scope, self.requested = False, None, None

    def close(self, *_):
        self.cancel_initial()
        self.drop_site()
        self.pool.shutdown(wait=False, cancel_futures=True)
        Gtk.main_quit()

    def home(self):
        self.cancel_initial()
        self.drop_site()
        self.views.set_visible_child(self.portal)
        self.tell()
        self.entry.set_text("")
        self.entry.set_progress_fraction(0)
        self.update()
        self.portal.grab_focus()

    def current(self):
        return self.site or self.portal

    def update(self):
        view = self.current()
        external = bool(self.site or self.pending)
        self.back.set_sensitive(external)
        self.forward.set_sensitive(not self.pending and view.can_go_forward())
        self.reader.set_sensitive(not self.pending)
        self.shield.set_visible(bool(self.site) and not self.reading)
        self.pictures.set_visible(bool(self.site) and not self.reading)
        self.pictures.set_label("Images on" if self.images else "Load images")
        self.pictures.set_sensitive(not self.images)
        self.badge.set_text("TOR" if external else "INTERNETS")
        if self.initial or self.pending or (self.site and self.site.is_loading()):
            self.spinner.start()
        else:
            self.spinner.stop()
        if not self.initial and not self.pending and not self.entry.is_focus():
            shown = (view.get_uri() or self.requested or "") if self.site else ""
            if self.entry.get_text() != shown:
                self.entry.set_text(shown)
                self.entry.set_position(0)

    def reload(self):
        self.cancel_initial()
        self.tell()
        if self.site:
            # WebKit can clear the URI when an onion connection fails before
            # commit. Retry only the address explicitly opened in this group.
            if not self.site.get_uri() and self.requested:
                self.load(self.requested)
            else:
                self.site.reload()
        elif not self.pending:
            self.portal.load_uri(HOME)

    def previous(self):
        if self.site and self.site.can_go_back():
            self.current().go_back()
        else:
            self.home()

    def changed(self, view, event):
        if view == self.current():
            if not self.initial and event in (WK.LoadEvent.STARTED, WK.LoadEvent.COMMITTED):
                self.tell()
            if view == self.site:
                self.clear_wait()
                if event in (WK.LoadEvent.STARTED, WK.LoadEvent.REDIRECTED):
                    self.wait_timer = GLib.timeout_add(850, self.show_wait)
            if event == WK.LoadEvent.COMMITTED and view == self.site:
                self.requested = view.get_uri()
            self.update()

    def progress(self, view, _):
        if view == self.current():
            n = view.get_estimated_load_progress()
            self.entry.set_progress_fraction(n if 0 < n < 1 else 0)

    def failed(self, view, event, uri, error):
        if view == self.current() and not error.matches(WK.network_error_quark(), WK.NetworkError.CANCELLED):
            self.clear_wait()
            self.tell("Page unavailable. Check the address, Tor connection and certificate. Press Ctrl+R to retry.")
            self.entry.set_progress_fraction(0)
        return True

    def crashed(self, view, reason):
        if view == self.portal:
            self.enabled = self.waiting = False
            self.home()
        elif view != self.site:
            return
        self.clear_wait()
        self.tell("This page stopped responding. Press Ctrl+R to reload it.")

    def download(self, context, download):
        if not self.site or self.site.get_context() != context or not self.enabled:
            download.cancel()
            return

        def choose(item, filename):
            picker = Gtk.FileChooserDialog(title="Save download", parent=self.window,
                                           action=Gtk.FileChooserAction.SAVE)
            picker.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
            picker.set_current_folder(str(Path.home() / "Downloads"))
            picker.set_current_name(Path(filename).name.lstrip(".") or "download")
            result = picker.run()
            uri = picker.get_uri()
            picker.destroy()
            if result == Gtk.ResponseType.OK and uri and self.site and self.site.get_context() == context:
                item.set_allow_overwrite(False)
                item.set_destination(uri)
            else:
                item.cancel()
            return True

        download.connect("decide-destination", choose)
        download.connect("failed", lambda *_: self.tell("Download cancelled or failed. Choose a new filename."))

    def keys(self, _, event):
        key = Gdk.keyval_name(event.keyval)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if key == "R" and event.state & Gdk.ModifierType.SHIFT_MASK and not self.pending:
                self.reader.set_active(not self.reading)
            elif key == "l":
                self.entry.grab_focus()
                self.entry.select_region(0, -1)
            elif key == "i":
                self.show_images()
            elif key == "f":
                self.show_find()
            elif key == "n":
                subprocess.Popen(["/usr/local/bin/web"], start_new_session=True)
            elif key == "r":
                self.reload()
            elif key == "w":
                self.home() if self.site or self.pending else self.window.destroy()
            elif key in ("plus", "equal", "minus", "0"):
                view = self.current()
                step = -0.1 if key == "minus" else 0.1
                view.set_zoom_level(1 if key == "0" else min(3, max(.5, view.get_zoom_level() + step)))
            else:
                return False
        elif event.state & Gdk.ModifierType.MOD1_MASK and key in ("Home", "Left", "Right"):
            {"Home": self.home, "Left": self.previous, "Right": self.current().go_forward}[key]()
        elif key == "F5":
            self.reload()
        elif key == "Escape" and self.find_bar.get_visible():
            self.hide_find()
        elif key == "Escape" and (self.pending or self.initial):
            self.home()
        elif key == "Escape" and self.site and self.site.is_loading():
            self.stop()
        elif key == "Escape" and self.entry.is_focus():
            self.current().grab_focus()
            self.update()
        else:
            return False
        return True


if __name__ == "__main__":
    focus = sys.argv[1:] == ["--focus-address"]
    browser = Browser(sys.argv[1] if not focus and len(sys.argv) > 1 else None)
    if focus:
        browser.entry.grab_focus()
    Gtk.main()
