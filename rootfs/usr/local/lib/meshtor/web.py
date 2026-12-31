"""A local start page and one disposable site view. No browser profile on disk."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from urllib.parse import urlencode, urlsplit
import sys
import subprocess

os.environ["TZ"] = "UTC"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rendering import accelerated
COMPOSITE = accelerated()
if not COMPOSITE:
    os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit2 as WK
from destinations import HOME, address, portal_address, site_key, site_policy, site_route, verification_frame, viewport

GLib.set_prgname("MeshTorWeb")


def start_sites():
    """Use only the on-image catalog. No favicon lookups, suggestions or probes."""
    catalog = Path(__file__).with_name("browser") / "sites.json"
    sites = {row["name"]: row for row in json.loads(catalog.read_text())}
    return {name: address(sites[name]["url"]) for name in ("DuckDuckGo", "The Guardian", "Tor Project")}


# Use DuckDuckGo's server-rendered form on its exact v3 service. The full
# search shell can finish loading without ever rendering search results.
SEARCH_PAGE = start_sites()["DuckDuckGo"]

GARRETT_DOWNLOADS = "https://gary23w.github.io/agent-garrett/"
GARRETT_PAGES = (GARRETT_DOWNLOADS, GARRETT_DOWNLOADS + "?upgrade=meshtor")
GARRETT_UPGRADES = (GARRETT_PAGES[1] + "#meshtor", GARRETT_DOWNLOADS + "meshtor.html")


def downloads_page(uri):
    return bool(uri) and uri.partition("#")[0] in GARRETT_PAGES


def navigation_address(text):
    """Upgrade the old built-in bookmark and search URLs, preserving exact query bytes."""
    target = address(text, typed=True)
    parts = urlsplit(target)
    if (parts.hostname == urlsplit(SEARCH_PAGE).hostname and parts.path in ("", "/")
            and not parts.fragment and (not parts.query or (
                parts.query.startswith("q=") and "&" not in parts.query))):
        return SEARCH_PAGE + ("?" + parts.query if parts.query else "")
    return target


def search_link(terms):
    # An explicit Search action is required. Never pass failed URLs, local
    # filenames or credentials to a search engine as an automatic fallback.
    query = terms.strip()
    if (not query or len(query) > 256 or any(ch in query for ch in "/\\@:#?=&")
            or "." in query.split()[0] or not query.isprintable()):
        return None
    return SEARCH_PAGE + "?" + urlencode({"q": query})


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


def make_view(local, proxy_uri=None, scripts=False, reading=False, third_party=False, *, account=None, simple=False):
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
    # Compositing is separate from exposing graphics APIs to the site.
    # Account views stay on the conservative software path.
    settings.set_hardware_acceleration_policy(
        WK.HardwareAccelerationPolicy.ON_DEMAND if COMPOSITE and not account
        else WK.HardwareAccelerationPolicy.NEVER)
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
                          default_content_security_policy=site_policy(scripts, reading, third_party,
                                                                      account=account, simple=simple))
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
    if local or account:
        view.connect("context-menu", lambda *_: True)
    return view


class WindowGate:
    """One read-only control poll per window. Never share site routes or storage."""

    def __init__(self):
        from workbench import Indicator
        self.read = Indicator().gate
        self.pages = set()
        self.timer = None
        self.pending = False
        self.pool = ThreadPoolExecutor(max_workers=1)

    def cancel_timer(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def attach(self, page):
        self.pages.add(page)
        self.cancel_timer()
        self.refresh()

    def detach(self, page):
        self.pages.discard(page)
        if not self.pages:
            self.cancel_timer()

    def refresh(self):
        self.timer = None
        if not self.pending and self.pages:
            self.pending = True
            batch = tuple(self.pages)
            self.pool.submit(self.read).add_done_callback(
                lambda f: GLib.idle_add(self.result, f, batch))
        return False

    def result(self, future, batch):
        import appearance
        self.pending = False
        if not self.pages:
            return False
        data = None if future.cancelled() or future.exception() else future.result()
        theme = appearance.read()
        for page in batch:
            if page in self.pages:
                page.gate_result(data, theme)
        if self.pages.difference(batch):
            # Tabs opened during a probe need a fresh decision.
            self.refresh()
        elif self.pages:
            now = GLib.get_monotonic_time()
            starting = any(not p.enabled and now - p.started < 45_000_000 for p in self.pages)
            self.timer = GLib.timeout_add(275 if starting else 1800, self.refresh)
        return False

    def close(self):
        self.pages.clear()
        self.cancel_timer()
        self.pool.shutdown(wait=False, cancel_futures=True)


class Browser:
    def __init__(self, initial, quick=False, tabs=None):
        self.tabs = tabs
        self.closed = False
        self.quick_panel = self.portal = None
        self.clock_start = self.first_document = self.page_finished = None
        self.generation = None
        self.enabled = False
        self.waiting = False
        self.initial = self.initial_timer = None
        self.site = None
        self.zoom_level = 1.0
        self.scope = self.owner = self.watch = self.pending = None
        self.upgrade_link = self.upgrade_click = None
        self.preparing = None
        self.scripts = False
        # Normal sites start in compatibility mode. The assistant's read-only
        # browsing tools have no way to opt into scripts or third parties.
        self.allow_scripts = self.third_party = not (tabs and tabs.managed)
        self.images = True
        self.reading = False
        self.hops = 0
        self.requested = None
        self.submitted_get = self.retry_route = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.chrome = tabs or self
        if not hasattr(self.chrome, "gate"):
            self.chrome.gate = WindowGate()
            self.chrome.palette = None
            self.chrome.css = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.chrome.css, 700)
        self.box = box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.window = tabs.window if tabs else Gtk.Window(title="MeshTor Web")
        if not tabs:
            self.window.set_default_size(1000, 660)
            self.window.maximize()
            self.window.connect("destroy", self.close)
            self.window.connect("key-press-event", self.keys)
            self.window.add(box)
        bar = Gtk.Box(spacing=5, name="toolbar")
        box.pack_start(bar, False, False, 0)
        if self.chrome.palette is None:
            import appearance
            self.style(appearance.read())

        def button(icon, title, action):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.SMALL_TOOLBAR)
            b.get_accessible().set_name(title)
            b.set_tooltip_text(title)
            b.connect("clicked", lambda _: action())
            bar.pack_start(b, False, False, 0)
            return b

        self.back = button("go-previous-symbolic", "Back", self.previous)
        self.forward = button("go-next-symbolic", "Forward", lambda: self.current().go_forward())
        self.loading = False
        self.refresh = button("view-refresh-symbolic", "Reload (Ctrl+R)",
                              lambda: self.stop() if self.loading else self.reload())
        button("go-home-symbolic", "Internets · close site (Alt+Home)", self.home)
        self.entry = Gtk.Entry()
        self.entry.get_accessible().set_name("Address, Ctrl+L")
        self.entry.set_width_chars(12)
        self.entry.set_placeholder_text("Enter an HTTPS or .onion address" if tabs and tabs.managed else
                                        "Enter an HTTPS or .onion address, or type a search")
        self.entry.connect("activate", self.enter)
        self.entry.connect("changed", self.edited)
        self.entry.connect("changed", self.cancel_initial)
        bar.pack_start(self.entry, True, True, 2)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(16, 16)
        bar.pack_start(self.spinner, False, False, 0)
        self.spinner.set_tooltip_text("Loading page")
        self.shield = Gtk.MenuButton(name="shield")
        self.shield.set_tooltip_text("Page settings  ·  F10")
        self.shield.get_accessible().set_name("Page settings, F10")
        chip = Gtk.Box(spacing=6)
        chip.pack_start(Gtk.Image.new_from_icon_name("preferences-system-symbolic", Gtk.IconSize.MENU), False, False, 0)
        self.mode = Gtk.Label(label="Page")
        chip.pack_start(self.mode, False, False, 0)
        chip.pack_start(Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU), False, False, 0)
        self.shield.add(chip)
        self.options = Gtk.Popover.new(self.shield)
        self.options.set_name("web-options")
        self.shield.set_popover(self.options)
        panel = Gtk.Box(name="preferences", orientation=Gtk.Orientation.VERTICAL, spacing=5, margin=15)
        self.options.add(panel)
        self.settings_title = Gtk.Label(name="site-title", xalign=0, max_width_chars=35, ellipsize=2)
        panel.pack_start(self.settings_title, False, False, 3)
        self.syncing = False

        def choice(text, tip, fn):
            item = Gtk.CheckButton(label=text)
            item.set_tooltip_text(tip)
            item.connect("toggled", lambda box: None if self.syncing else fn(box))
            panel.pack_start(item, False, False, 0)
            return item

        zoom_row = Gtk.Box(spacing=7)
        zoom_row.pack_start(Gtk.Label(label="Zoom", xalign=0), True, True, 6)
        for text, step, tip in (("−", -.1, "Zoom out"), ("100%", 0, "Reset zoom"), ("+", .1, "Zoom in")):
            control = Gtk.Button(label=text)
            control.get_accessible().set_name(tip)
            control.set_tooltip_text(tip)
            control.connect("clicked", lambda _, n=step: self.zoom(n))
            if not step:
                self.scale = control
            zoom_row.pack_start(control, False, False, 0)
        panel.pack_start(zoom_row, False, False, 2)
        self.pictures = choice("Show images", "Load images in this tab  ·  Ctrl+I", self.images_changed)
        self.reader = choice("Text only", "Local formatting without images, scripts or forms  ·  Ctrl+Shift+R",
                             self.reading_changed)
        panel.pack_start(Gtk.Separator(), False, False, 5)
        self.toggle = choice("JavaScript and media", "Allow scripts and user-initiated media in this tab",
                             lambda box: self.permission("allow_scripts", box))
        self.third = choice("Third-party HTTPS resources", "Some sites use other servers for styles, images and scripts",
                            lambda box: self.permission("third_party", box))
        self.summary = Gtk.Label(xalign=0, wrap=True, max_width_chars=36)
        panel.pack_start(self.summary, False, False, 2)
        self.fresh = Gtk.Button(label="New private session")
        self.fresh.set_tooltip_text("Clear this site and request a new Tor isolation group. Keep these settings.")
        self.fresh.connect("clicked", lambda _: self.restart(self.scripts))
        panel.pack_start(self.fresh, False, False, 4)
        panel.show_all()
        bar.pack_start(self.shield, False, False, 0)
        self.badge = Gtk.Button(label="LOCAL", name="route")
        self.badge.set_size_request(76, -1)
        self.badge.set_tooltip_text("Connection and page speed  ·  F6")
        self.badge.connect("clicked", lambda *_: self.route_details())
        self.timing = Gtk.Popover.new(self.badge)
        self.timing_label = Gtk.Label(margin=14, xalign=0)
        self.timing.add(self.timing_label)
        self.timing_label.show()
        bar.pack_start(self.badge, False, False, 0)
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
        self.alert = Gtk.Box(name="notice", spacing=8)
        self.notice = Gtk.Label(wrap=True, xalign=0)
        self.alert.pack_start(self.notice, True, True, 4)
        self.search_button = Gtk.Button(label="Search DuckDuckGo")
        self.search_button.connect("clicked", self.search_terms)
        self.alert.pack_start(self.search_button, False, False, 0)
        self.retry = Gtk.Button(label="Try again")
        self.retry.connect("clicked", lambda *_: self.reload())
        self.alert.pack_start(self.retry, False, False, 0)
        dismiss = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        dismiss.get_accessible().set_name("Dismiss message")
        dismiss.connect("clicked", lambda *_: self.tell())
        self.alert.pack_start(dismiss, False, False, 0)
        self.alert.show_all()
        self.alert.set_no_show_all(True)
        self.tell()
        box.pack_start(self.alert, False, False, 0)
        # Keep feedback out of the site's size calculation. A slow connection
        # must not change the letterbox or move a target under the pointer.
        stage = Gtk.Overlay()
        box.pack_start(stage, True, True, 0)
        self.views = Gtk.Stack()
        self.views.set_homogeneous(False)
        stage.add(self.views)
        self.wait_box = Gtk.Box(name="waiting", spacing=16, halign=Gtk.Align.CENTER,
                                valign=Gtk.Align.END, margin_bottom=18)
        self.wait_text = Gtk.Label()
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        column.pack_start(self.wait_text, False, False, 0)
        # A portal excerpt stays in native chrome, outside the website.
        self.excerpt = Gtk.Label(wrap=True, xalign=0)
        self.excerpt.set_max_width_chars(44)
        self.excerpt.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.excerpt.set_ellipsize(Pango.EllipsizeMode.END)
        self.excerpt.set_lines(8)
        self.excerpt.set_no_show_all(True)
        column.pack_start(self.excerpt, False, False, 0)
        self.wait_box.pack_start(column, False, False, 0)
        stop = Gtk.Button(label="Stop")
        stop.connect("clicked", lambda _: self.stop())
        self.wait_box.pack_start(stop, False, False, 0)
        stage.add_overlay(self.wait_box)
        self.wait_box.show_all()
        self.wait_box.set_no_show_all(True)
        self.wait_box.hide()
        self.outside = Gtk.Overlay()
        self.outside.add(Gtk.DrawingArea(name="shade"))
        self.outside.connect("get-child-position", self.position)
        self.views.add(self.outside)
        if quick:
            self.install_quick()
        else:
            self.install_portal()
        (box if tabs else self.window).show_all()
        self.update()
        if initial and initial != HOME:
            self.hold(initial)

    def install_quick(self):
        # No webpage or JavaScript process is needed to start typing.
        from desktop import mesh
        self.quick_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, name="quick")
        self.views.add(self.quick_panel)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13,
                        halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.quick_panel.pack_start(panel, True, True, 0)
        curve = Gtk.DrawingArea()
        curve.set_size_request(380, 86)
        curve.connect("draw", lambda a, cr: mesh(a, cr, self.chrome.accent))
        panel.pack_start(curve, False, False, 0)
        panel.pack_start(Gtk.Label(label="MeshTor Web", name="web-title"), False, False, 0)
        panel.pack_start(Gtk.Label(label="Ctrl+L  ·  Enter an HTTPS or onion address", name="web-tip"), False, False, 0)
        if not (self.tabs and self.tabs.managed):
            panel.pack_start(Gtk.Label(label="ONION SHORTCUTS", name="connection"), False, False, 4)
            links = Gtk.Box(spacing=9, homogeneous=True, halign=Gtk.Align.CENTER)
            for (name, uri), symbol in zip(start_sites().items(),
                                           ("edit-find-symbolic", "text-x-generic-symbolic", "help-browser-symbolic")):
                item = Gtk.Button(label=name, name="onion-link", always_show_image=True)
                item.set_image(Gtk.Image.new_from_icon_name(symbol, Gtk.IconSize.MENU))
                item.set_tooltip_text(name + " · Onion service")
                item.connect("clicked", lambda _, target=uri: self.submit(target))
                links.pack_start(item, True, True, 0)
            panel.pack_start(links, False, False, 0)
        start = Gtk.Button(label="Internets and onion library", name="open-internets")
        start.set_tooltip_text("Alt+Home")
        start.connect("clicked", lambda *_: self.home())
        start.set_halign(Gtk.Align.CENTER)
        panel.pack_start(start, False, False, 8)
        self.views.set_visible_child(self.quick_panel)
        self.quick_panel.show_all()
        self.started = GLib.get_monotonic_time()
        self.chrome.gate.attach(self)

    def gate_result(self, data, theme):
        if self.closed or self.portal:
            return
        self.style(theme)
        if data:
            self.network(data["generation"], data["web"], data["waiting"])
        elif self.generation:
            # A failed control request can never open a site.
            self.network(self.generation, False, False)
        if not self.portal and not self.closed:
            self.route_badge()

    def install_portal(self):
        self.chrome.gate.detach(self)
        if self.quick_panel is not None:
            self.quick_panel.destroy()
            self.quick_panel = None
        self.portal = self.attach(True)
        manager = self.portal.get_user_content_manager()
        manager.connect("script-message-received::mesh", self.message)
        manager.register_script_message_handler("mesh")
        self.views.set_visible_child(self.portal)
        self.portal.load_uri(HOME)

    def route_details(self):
        label = "Tor site session" if self.site else "Local page"
        if self.site:
            label += "\nScripts " + ("enabled" if self.scripts else "blocked")
            label += "\nImages " + ("enabled" if self.images and not self.reading else "blocked")
        if self.clock_start is not None and self.site:
            label += "\n\nFirst document     " + self.elapsed(self.first_document)
            label += "\nPage finished       " + self.elapsed(self.page_finished)
            label += "\n\nLocal navigation timing. No history."
        self.timing_label.set_text(label)
        self.timing.popup()

    def elapsed(self, when):
        return f"{(when - self.clock_start)/1e6:.2f} s" if when else "—"

    def style(self, theme):
        if self.chrome.palette == theme:
            return
        self.chrome.palette = theme
        icon = "meshtor-standard" if theme == "Standard" else "meshtor"
        self.window.set_icon_from_file(f"/usr/share/pixmaps/{icon}.png")
        bg, fg, line, panel = (("#081622", "#76f2c7", "#20394a", "#112331")
                               if theme == "Standard" else
                               ("#100b0b", "#ff792e", "#442922", "#211516"))
        self.chrome.accent = fg
        self.chrome.css.load_from_data(f"""
            #toolbar button, #toolbar entry, #pages tab {{ transition:none; }}
            #pages, #pages header, #pages tabs {{ background:{bg}; color:#eee9e7; border:0; }}
            #pages tab {{ background:{bg}; color:#c0b5b2; padding:3px 10px; border:0; box-shadow:none; }}
            #pages tab:hover {{ background:{line};color:#fff; }}
            #pages tab:checked {{ background:{panel}; color:#fff; box-shadow: inset 0 2px {fg}; }}
            #pages header > button {{ padding:4px 9px; }}
            #pages header button {{ padding:2px; min-width:20px; min-height:20px; background:transparent; border:0; box-shadow:none; color:#eae2de; }}
            #pages header button:hover {{ background:{panel}; color:{fg}; }}
            #control {{ color:{fg};font:bold 12px 'DejaVu Sans'; }}
            #quick {{ background: {bg}; color: #f4f1ee; }}
            #web-title {{ font: bold 36px 'Chakra Petch'; }}
            #web-tip {{ font: 15px 'DejaVu Sans'; }}
            #connection {{ font: bold 14px 'DejaVu Sans'; color:{fg};letter-spacing:2px; }}
            #open-internets {{ background:{panel};color:{fg};padding:10px 20px;border:1px solid {line}; }}
            #onion-link {{background:{panel};color:#f3edeb;border:1px solid {line};padding:10px 11px;border-radius:8px;}}
            #onion-link image {{color:{fg};margin-right:5px;}}
            #onion-link:hover, #open-internets:hover {{ border-color:{fg}; }}
            #toolbar {{ padding: 6px 10px; background: {bg}; border-bottom: 1px solid {line}; }}
            #toolbar button {{ padding:5px; min-width:22px; min-height:20px; background: transparent; color: #eee9e7; border: 0; box-shadow: none; }}
            #toolbar button:hover {{ background: {panel}; color: {fg}; }}
            #toolbar button:checked {{ background: {fg}; color: {bg}; }}
            #toolbar button:disabled {{ color: #aa9b98; }}
            #toolbar entry {{ padding:2px 11px; border-radius:7px; background:{panel};color:#f4f1ee;border:1px solid {line}; }}
            #toolbar entry progress {{ background:transparent;border:0;box-shadow:inset 0 -2px {fg}; }}
            #toolbar entry selection {{ background:{fg}; color:{bg}; }}
            #toolbar entry:focus {{ border-color: {fg}; }}
            #shade {{ background: {bg}; }}
            #waiting {{ padding: 12px 16px; border-radius: 6px; color: #f4f1ee; background: {panel}; border: 1px solid {line}; }}
            #waiting button {{ background: {bg}; color: {fg}; border: 1px solid {line}; }}
            #waiting button:hover {{ border-color: {fg}; }}
            #toolbar #shield {{ border: 1px solid {line}; background: {panel}; color: {fg}; }}
            #web-options {{ background:{panel}; color:#f5ede8; border:1px solid {line}; }}
            #preferences button {{ background:{bg}; color:{fg}; padding:7px; border:1px solid {line}; }}
            #preferences button:disabled {{ color:#a09999; }}
            #preferences checkbutton:hover {{ background:{line}; }}
            #preferences checkbutton {{ padding:5px; color:#efeae7; }}
            #preferences checkbutton:disabled {{ color:#a09999; }}
            #preferences checkbutton check:checked {{ background:{fg}; color:{bg}; border-color:{fg}; }}
            #preferences #site-title {{ color:{fg}; font:bold 15px 'DejaVu Sans'; }}
            #toolbar #shield:hover {{ border-color: {fg}; }}
            #toolbar spinner {{ color: {fg}; }}
            #toolbar #route {{ color: {fg}; font: bold 13px 'Rajdhani'; padding:3px 6px; }}
            #notice {{padding:6px 12px; background:{panel};color:#f8e3d4;}}
            #notice button {{padding:4px 9px; background:{bg};color:{fg};border:1px solid {line}; }}
            #notice button:hover {{border-color:{fg};}}
        """.encode())

    @staticmethod
    def position(area, child, allocation):
        width, height = area.get_allocated_width(), area.get_allocated_height()
        w, h = viewport(width, height)
        allocation.x, allocation.y = (width - w) // 2, (height - h) // 2
        allocation.width, allocation.height = w, h
        return True

    def attach(self, local, proxy=None):
        view = make_view(local, proxy, self.scripts, not local and self.reading, self.third_party)
        if not local:
            view.get_settings().set_auto_load_images(self.images and not self.reading)
            view.connect("context-menu", self.context_menu)
            if self.scope == ("https", "gary23w.github.io") and not (self.tabs and self.tabs.managed):
                view.connect("mouse-target-changed", self.upgrade_target)
                view.connect("button-release-event", self.upgrade_release)
        view.set_zoom_level(self.zoom_level)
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
            view.set_opacity(0)
            self.outside.add_overlay(view)
        view.show()
        return view

    def zoom(self, step):
        self.zoom_level = min(3, max(.5, round(self.zoom_level + step, 1))) if step else 1.0
        self.scale.set_label(f"{self.zoom_level:.0%}")
        if self.current():
            self.current().set_zoom_level(self.zoom_level)

    def context_menu(self, view, menu, event, hit):
        # Keep native text editing, without generic WebKit navigation, save,
        # open-in-window, extension actions or access to local applications.
        if view != self.site or (self.tabs and self.tabs.managed):
            return True
        action = WK.ContextMenuAction
        allowed = {action.COPY, action.CUT, action.PASTE, action.PASTE_AS_PLAIN_TEXT, action.SELECT_ALL}
        uri = None
        if hit.context_is_link():
            try:
                uri = address(hit.get_link_uri())
                allowed.add(action.COPY_LINK_TO_CLIPBOARD)
            except ValueError:
                pass
        for item in list(menu.get_items()):
            if item.get_stock_action() not in allowed:
                menu.remove(item)
        if uri and self.tabs:
            open_tab = Gio.SimpleAction.new("open-private-tab", None)
            open_tab.connect("activate", lambda *_: self.new_tab(view, uri))
            menu.prepend(WK.ContextMenuItem.new_from_gaction(open_tab, "Open link in new tab", None))
        return menu.get_n_items() == 0

    def reading_changed(self, button):
        self.permission("reading", button)

    def permission(self, name, button):
        setattr(self, name, button.get_active())
        if self.site:
            self.restart(self.allow_scripts)
        else:
            self.update()

    def images_changed(self, button):
        self.images = button.get_active()
        if self.site and not self.reading:
            if not self.images:
                # Images that already painted remain visible until a clean reload.
                self.restart(self.scripts)
                return
            self.site.get_settings().set_auto_load_images(True)
        self.update()

    def settings(self):
        active = bool(self.site)
        state = (active, self.scope, self.reading, self.images, self.allow_scripts, self.third_party,
                 bool(self.pending), bool(self.tabs and self.tabs.managed))
        if getattr(self, "_settings_state", None) == state:
            return
        self._settings_state = state
        self.syncing = True
        try:
            self.mode.set_text("Text" if self.reading else "Page" if self.allow_scripts else "Scripts off")
            self.settings_title.set_text(self.scope[1] if active else "Website settings")
            self.pictures.set_active(self.images and not self.reading)
            self.pictures.set_sensitive(not self.reading and not self.pending)
            self.reader.set_sensitive(not self.pending)
            self.reader.set_active(self.reading)
            permitted = not self.pending and not self.reading and not (self.tabs and self.tabs.managed)
            self.toggle.set_sensitive(permitted)
            self.toggle.set_active(self.allow_scripts and not self.reading)
            self.third.set_sensitive(permitted and self.allow_scripts)
            self.third.set_active(self.third_party and self.allow_scripts and not self.reading)
            self.fresh.set_sensitive(active and not self.pending)
            self.summary.set_text(
                "Text only uses local styling. Scripts, images and forms are off." if self.reading else
                "These settings follow this tab. Scripts and third parties can identify you. Changing access reloads the site."
                if self.allow_scripts else "Scripts and third-party requests are blocked in this tab.")
        finally:
            self.syncing = False

    def show_find(self):
        if not self.pending and self.current():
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

    def tell(self, message="", *, retry=False):
        self.notice.set_text(message)
        self.notice.set_visible(bool(message))
        self.search_button.hide()
        self.retry.set_visible(retry)
        self.alert.set_visible(bool(message))

    def message(self, _, result):
        if self.closed or not self.portal or not portal_address(self.portal.get_uri()):
            return
        data = json.loads(result.get_js_value().to_string())
        if "visit" in data:
            if self.generation and data.get("generation") == self.generation:
                self.submit(data["visit"])
                preview = data.get("excerpt")
                if self.pending and isinstance(preview, str) and preview:
                    self.wait_text.set_text("Internet owner’s copy · Opening live site…")
                    self.excerpt.set_text(preview[:500])
                    self.excerpt.show()
                    self.wait_box.show()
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

    def edited(self, *_):
        if self.search_button.get_visible():
            self.tell()

    def enter(self, entry):
        text = entry.get_text()
        if not (self.tabs and self.tabs.managed) and search_link(text):
            self.tell("Search these words on DuckDuckGo Lite over Tor?")
            self.search_button.show()
            return
        self.submit(text)

    def search_terms(self, *_):
        target = search_link(self.entry.get_text())
        if target and self.search_button.get_visible() and not (self.tabs and self.tabs.managed):
            self.tell()
            self.submit(target)

    def submit(self, text):
        # Only explicit submissions can wait. Never repeat a redirect, form or retry.
        if ((self.waiting and self.generation) or self.generation is None) and not (
                self.site or self.pending) and text != HOME:
            self.hold(text)
        else:
            self.open(text)

    def hold(self, text):
        self.cancel_initial()
        try:
            target = navigation_address(text)
        except ValueError as error:
            self.tell(str(error))
            return
        self.entry.set_text(target)
        self.entry.set_position(0)
        self.initial = target
        self.initial_timer = GLib.timeout_add(45000, self.expire_initial)
        self.tell()
        self.update()

    def cancel_initial(self, *_):
        if self.initial is None:
            return
        self.initial = None
        if self.initial_timer is not None:
            GLib.source_remove(self.initial_timer)
            self.initial_timer = None
        self.tell()
        self.update()

    def expire_initial(self):
        self.initial_timer = None
        if self.initial:
            self.cancel_initial()
            self.tell("Tor is still connecting. Press Enter in the address bar to try again.")
        return False

    def upgrade_target(self, view, hit, _modifiers):
        if view == self.site:
            uri = hit.get_link_uri() if hit.context_is_link() else None
            self.upgrade_link = uri if uri in GARRETT_UPGRADES else None

    def upgrade_release(self, view, event):
        # A navigation gesture alone can be inherited by page scripts. Match the
        # native pointer event and the link WebKit hit before navigation, once.
        self.upgrade_click = None
        if (self.upgrade_link and event.button == 1 and view == self.site and self.enabled
                and not self.reading and downloads_page(view.get_uri())):
            resource = view.get_main_resource()
            if resource and downloads_page(resource.get_uri()):
                response = resource.get_response()
                if response and response.get_status_code() == 200:
                    self.upgrade_click = (self.upgrade_link, GLib.get_monotonic_time())
        return False

    def upgrade_requested(self, view, action, request, kind):
        click, self.upgrade_click = self.upgrade_click, None
        return (click is not None and self.enabled and not self.closed and not self.reading
                and view == self.site and self.scope == ("https", "gary23w.github.io")
                and (not self.tabs or (not self.tabs.managed and self.tabs.current() == self))
                and kind == WK.PolicyDecisionType.NAVIGATION_ACTION
                and action.get_navigation_type() == WK.NavigationType.LINK_CLICKED
                and action.is_user_gesture() and not action.is_redirect()
                and action.get_mouse_button() == 1 and request.get_http_method() == "GET"
                and request.get_uri() == click[0] and click[0] in GARRETT_UPGRADES
                and 0 <= GLib.get_monotonic_time() - click[1] <= 2_000_000
                and os.getuid() == os.geteuid() != 0)

    def upgrade_garrett(self):
        # No shell, browser arguments, URI, or site-supplied package location.
        try:
            Gio.Subprocess.new(
                ["/usr/bin/python3", "-I", "-B", "/usr/local/lib/meshtor/garrett_update.py"],
                Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self.tell("Could not open the Agent Garrett updater.")

    def decide(self, view, decision, kind, local):
        if not local and view != self.site:
            decision.ignore()
            return True
        if kind == WK.PolicyDecisionType.RESPONSE:
            if not local and verification_frame(decision.get_response().get_uri()):
                if decision.is_main_frame_main_resource() and self.scope != site_key(decision.get_response().get_uri()):
                    decision.ignore()
                    return True
                return False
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
        if self.upgrade_requested(view, action, request, kind):
            decision.ignore()
            self.upgrade_garrett()
            return True
        if not popup and self.enabled and self.scripts and self.third_party and verification_frame(uri):
            # The CSP admits this exact frame. The response guard prevents it
            # from replacing the top document in a different site's group.
            decision.use()
            return True
        try:
            scope = site_key(uri)
        except ValueError:
            decision.ignore()
            if action.is_user_gesture() or action.is_redirect():
                self.tell("Use HTTPS or a valid .onion address.")
            return True
        if not self.enabled or (popup and not action.is_user_gesture()):
            decision.ignore()
        elif scope == self.scope and not popup:
            decision.use()
        else:
            # Never replay a form body, Referer or site headers into a new group.
            decision.ignore()
            if popup and request.get_http_method() == "GET" and self.tabs and not self.tabs.managed:
                GLib.idle_add(self.new_tab, view, uri)
                return True
            if request.get_http_method() != "GET" or not (action.is_user_gesture() or action.is_redirect()):
                self.tell("Blocked an automatic site change. Open the destination from the address bar.")
            elif self.hops >= 8 and not action.is_user_gesture():
                self.tell("Too many redirects. Try a direct address.")
            else:
                hops = 0 if action.is_user_gesture() else self.hops + 1
                GLib.idle_add(self.follow, view, uri, hops)
        return True

    def new_tab(self, view, uri):
        if self.site == view and self.enabled:
            self.tabs.add(uri, source=self)
        return False

    def follow(self, view, target, hops):
        if view == self.site:
            self.open(target, hops=hops)
        return False

    def open(self, text, *, reset=False, scripts=None, hops=0):
        self.cancel_initial()
        if text == HOME:
            return self.home()
        try:
            target = navigation_address(text)
            scope = site_key(target)
        except ValueError as error:
            self.tell(str(error))
            return
        if not self.enabled:
            self.tell("Web access is off or Tor is connecting. Check the status in Internets.")
            return
        self.hops = hops
        self.tell()
        if (self.site and self.scope == scope and not reset and not self.pending
                and not self.retry_route and self.site.get_uri()):
            self.load(target)
            return
        # A user retry gets a fresh lease with confirmed stream setup.
        # Do not penalize the initial public HTTPS visit or a different site.
        confirm = (target == self.requested and scope[0] == "https" and not scope[1].endswith(".onion")
                   and (self.retry_route or (reset and self.submitted_get)))
        self.drop_site()
        self.clock_start = GLib.get_monotonic_time()
        if self.entry.get_text() != target:
            self.entry.set_text(target)
        self.entry.set_position(0)
        self.views.set_visible_child(self.outside)
        scripts = (self.allow_scripts if scripts is None else scripts) and not self.reading
        # Only start the submitted origin. Editing, opening a blank tab or
        # looking through the library must never generate network traffic.
        self.pending = self.pool.submit(site_route, self.generation, scope[1], scripts and self.third_party,
                                        443 if scope[0] == "https" else 80, confirm=confirm)
        self.update()
        self.pending.add_done_callback(
            lambda result: GLib.idle_add(self.ready, result, target, scope, scripts))

    def ready(self, result, target, scope, scripts):
        if result != self.pending:
            if not result.cancelled() and not result.exception():
                result.result()[0].close()
            return False
        try:
            self.owner, proxy = result.result()
            self.preparing = target
            self.watch = GLib.io_add_watch(
                self.owner.fileno(), GLib.PRIORITY_DEFAULT,
                GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self.revoked)
            self.scope, self.scripts = scope, scripts
            self.site = self.attach(False, proxy)
        except (OSError, RuntimeError, ValueError):
            self.home()
            self.tell("A private Tor connection is unavailable. Check Internets and try again.")
            return False
        # Keep the new renderer dark until its first document commits.
        # Progress and Stop belong in the toolbar, never over site content.
        return False

    def load(self, target):
        if self.requested is not None:
            self.clock_start = GLib.get_monotonic_time()
            self.first_document = self.page_finished = None
        self.requested = target
        self.submitted_get, self.retry_route = True, False
        # Tor may take seconds. Leave a newly edited address and its cursor
        # alone when an earlier submission is finally ready to load.
        editing = self.entry.is_focus() and self.entry.get_text() != target
        if not editing:
            if not self.tabs or self.tabs.current() == self:
                self.site.grab_focus()
            if self.entry.get_text() != target:
                self.entry.set_text(target)
            self.entry.set_position(0)
        self.site.load_uri(target)
        self.update()

    def restart(self, scripts):
        self.options.popdown()
        if self.site:
            target = self.site.get_uri() or self.requested or self.preparing
            if target:
                self.open(target, reset=True, scripts=scripts)

    def revoked(self, *_):
        if self.preparing:
            try:
                reply = self.owner.recv(1)
            except BlockingIOError:
                return True
            except OSError:
                reply = b""
            target, self.preparing, self.pending = self.preparing, None, None
            if reply == b"R" and self.enabled and self.site:
                self.load(target)
                return True
            if reply == b"E" and self.site:
                self.clear_wait()
                self.requested = target
                self.retry_route = True
                self.tell("Couldn’t reach this site. Check the address or try again.", retry=True)
                self.update()
                return True
        self.watch = None
        self.home()
        self.tell("Site closed. The Internet or its Tor connection changed.")
        return False

    def clear_wait(self):
        self.wait_box.hide()
        self.excerpt.hide()
        self.excerpt.set_text("")

    def stop(self):
        self.clear_wait()
        if self.initial or self.pending:
            self.home()
            return
        if self.site:
            self.site.stop_loading()
            self.tell("Loading stopped.", retry=True)

    def drop_site(self):
        self.preparing = None
        self.hide_find()
        self.clock_start = self.first_document = self.page_finished = None
        self.link_list = (None, None, [])
        self.timing.popdown()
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
        self.upgrade_link = self.upgrade_click = None
        self.scripts, self.scope, self.requested = False, None, None
        self.submitted_get = self.retry_route = False

    def close(self, *_):
        if self.closed:
            return
        self.closed = True
        self.cancel_initial()
        self.drop_site()
        self.chrome.gate.detach(self)
        if self.portal:
            self.portal.stop_loading()
        self.pool.shutdown(wait=False, cancel_futures=True)
        if not self.tabs:
            self.gate.close()
            Gtk.StyleContext.remove_provider_for_screen(Gdk.Screen.get_default(), self.css)
            Gtk.main_quit()

    def home(self):
        self.cancel_initial()
        self.drop_site()
        if not self.portal:
            self.install_portal()
        self.views.set_visible_child(self.portal)
        self.tell()
        self.entry.set_text("")
        self.entry.set_progress_fraction(0)
        self.update()
        if not self.tabs or self.tabs.current() == self:
            self.portal.grab_focus()

    def current(self):
        return self.site or self.portal

    def route_badge(self):
        if self.site or self.pending:
            badge = "TOR"
        elif self.portal:
            badge = "INTERNETS"
        else:
            badge = "READY" if self.enabled else "STARTING" if self.waiting else "OFFLINE" if self.generation else "LOCAL"
        if self.badge.get_label() != badge:
            self.badge.set_label(badge)

    def update(self):
        view = self.current()
        external = bool(self.site or self.pending)
        self.back.set_sensitive(external)
        self.forward.set_sensitive(bool(view and not self.pending and view.can_go_forward()))
        self.settings()
        self.route_badge()
        if self.tabs:
            self.tabs.title(self)
        busy = bool(self.initial or self.pending or (self.site and self.site.is_loading()))
        if busy != self.loading:
            self.loading = busy
            title = "Stop (Esc)" if busy else "Reload (Ctrl+R)"
            icon = "process-stop-symbolic" if busy else "view-refresh-symbolic"
            self.refresh.get_image().set_from_icon_name(icon, Gtk.IconSize.SMALL_TOOLBAR)
            self.refresh.set_tooltip_text(title)
            self.refresh.get_accessible().set_name(title)
            if busy:
                self.spinner.start()
            else:
                self.spinner.stop()
                self.entry.set_progress_fraction(0)
        if not self.initial and not self.pending and not self.entry.is_focus():
            shown = (view.get_uri() or self.requested or "") if self.site else ""
            if self.entry.get_text() != shown:
                self.entry.set_text(shown)
                self.entry.set_position(0)

    def reload(self):
        if self.pending:
            return
        self.cancel_initial()
        self.tell()
        if self.site:
            # A failed first navigation may leave a stale URI in WebKit.
            # Only this user gesture can retry it, on a fresh isolated route.
            if self.requested and (self.retry_route or self.submitted_get and not self.site.get_uri()):
                self.open(self.requested, reset=True, scripts=self.scripts)
            else:
                self.site.reload()
        elif not self.pending and self.portal:
            self.portal.load_uri(HOME)
        elif not self.pending:
            self.entry.grab_focus()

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
                if event == WK.LoadEvent.STARTED:
                    self.upgrade_link = self.upgrade_click = None
                    self.link_list = (None, None, [])
                if event in (WK.LoadEvent.REDIRECTED, WK.LoadEvent.COMMITTED):
                    self.submitted_get = False
                if event in (WK.LoadEvent.COMMITTED, WK.LoadEvent.FINISHED):
                    self.clear_wait()
                if event == WK.LoadEvent.COMMITTED:
                    view.set_opacity(1)
                now = GLib.get_monotonic_time()
                if event == WK.LoadEvent.STARTED and (self.page_finished or not self.clock_start):
                    self.clock_start, self.first_document, self.page_finished = now, None, None
                elif event == WK.LoadEvent.COMMITTED:
                    self.requested = view.get_uri()
                    self.retry_route = False
                    self.first_document = now
                elif event == WK.LoadEvent.FINISHED and self.first_document:
                    self.page_finished = now
                    if self.timing.get_visible():
                        self.route_details()
            self.update()

    def progress(self, view, _):
        if view == self.current():
            n = view.get_estimated_load_progress()
            self.entry.set_progress_fraction(n if 0 < n < 1 else 0)

    def failed(self, view, event, uri, error):
        if view == self.current() and not error.matches(WK.network_error_quark(), WK.NetworkError.CANCELLED):
            self.clear_wait()
            if view == self.site and self.submitted_get and event == WK.LoadEvent.STARTED:
                self.retry_route = True
            if error.matches(WK.network_error_quark(), WK.NetworkError.FAILED):
                self.tell("Couldn’t load the page. Check the site address and your connection.", retry=True)
            else:
                self.tell("This page is unavailable. Check the address or try again.", retry=True)
            self.entry.set_progress_fraction(0)
        return True

    def crashed(self, view, reason):
        if view == self.portal:
            self.enabled = self.waiting = False
            self.home()
        elif view != self.site:
            return
        self.clear_wait()
        self.entry.set_progress_fraction(0)
        self.tell("This tab stopped responding. Reload it to continue.", retry=True)

    def download(self, context, download):
        if ((self.tabs and self.tabs.managed) or not self.site or
                self.site.get_context() != context or not self.enabled):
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
            elif key == "i" and self.pictures.get_sensitive():
                self.pictures.set_active(not self.images)
            elif key == "f":
                self.show_find()
            elif key == "n":
                subprocess.Popen(["/usr/local/bin/web"], start_new_session=True)
            elif key == "r":
                self.reload()
            elif key == "w":
                self.home() if self.site or self.pending else self.window.destroy()
            elif key in ("plus", "equal", "minus", "0"):
                self.zoom(0 if key == "0" else -.1 if key == "minus" else .1)
            else:
                return False
        elif event.state & Gdk.ModifierType.MOD1_MASK and key in ("Home", "Left", "Right"):
            if key != "Right" or self.current():
                {"Home": self.home, "Left": self.previous, "Right": lambda: self.current().go_forward()}[key]()
        elif key == "F10":
            self.shield.set_active(not self.shield.get_active())
        elif key == "F6":
            self.route_details()
        elif key == "F5":
            self.reload()
        elif key == "Escape" and self.find_bar.get_visible():
            self.hide_find()
        elif key == "Escape" and (self.pending or self.initial):
            self.home()
        elif key == "Escape" and self.site and self.site.is_loading():
            self.stop()
        elif key == "Escape" and self.entry.is_focus():
            if self.current():
                self.current().grab_focus()
            else:
                self.entry.set_text("")
            self.update()
        else:
            return False
        return True


class WebTabs:
    """Own only this window's ephemeral tabs. Each site owns a distinct gateway lease."""
    LIMIT = 6

    def __init__(self, initial=None, quick=False, managed=False):
        self.managed = managed
        self.window = Gtk.Window(title="MeshTor Web  ·  Agent Garrett" if managed else "MeshTor Web")
        self.window.set_default_size(1000, 660)
        self.window.maximize()
        self.window.connect("destroy", self.finish)
        self.window.connect("key-press-event", self.keys)
        self.pages = {}
        self.number = 0
        self.book = Gtk.Notebook(name="pages", scrollable=True, show_border=False)
        self.book.connect("switch-page", self.switched)
        self.window.add(self.book)
        more = Gtk.Button.new_from_icon_name("list-add-symbolic", Gtk.IconSize.BUTTON)
        more.set_tooltip_text("New private tab  ·  Ctrl+T")
        more.get_accessible().set_name("New private tab")
        more.connect("clicked", lambda *_: self.add())
        self.book.set_action_widget(more, Gtk.PackType.END)
        if managed:
            notice = Gtk.Label(label="  GARRETT  ", name="control")
            notice.set_tooltip_text("Garrett can use these tabs. Keep passwords in your own browser.")
            notice.show()
            self.book.set_action_widget(notice, Gtk.PackType.START)
        self.book.show_all()
        more.show()
        self.add(initial, quick)
        self.window.show_all()
        if quick and not initial:
            self.current().entry.grab_focus()

    def current(self):
        return self.pages.get(self.book.get_nth_page(self.book.get_current_page()))

    def add(self, initial=None, quick=True, source=None):
        if len(self.pages) >= self.LIMIT:
            self.current().tell("Six tabs are open. Close one with Ctrl+W to free memory.")
            return None
        p = Browser(None if source else initial, quick=quick, tabs=self)
        if source:
            # Opening a link in a new tab never restores disabled features.
            p.reading, p.images = source.reading, source.images
            p.allow_scripts, p.third_party = source.allow_scripts, source.third_party
            p.generation = source.generation
            p.hold(initial)
        self.number += 1
        p.number = self.number
        self.pages[p.box] = p
        head = Gtk.Box(spacing=4)
        p.caption = Gtk.Label(xalign=0, width_chars=18, max_width_chars=24, ellipsize=2)
        head.pack_start(p.caption, True, True, 0)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close.set_tooltip_text("Close tab  ·  Ctrl+W")
        close.get_accessible().set_name("Close tab " + str(p.number))
        close.connect("clicked", lambda *_: self.remove(p))
        head.pack_start(close, False, False, 0)
        head.show_all()
        self.title(p)
        idx = self.book.append_page(p.box, head)
        self.book.set_tab_reorderable(p.box, True)
        self.book.set_current_page(idx)
        if quick and not initial:
            p.entry.grab_focus()
        return p

    def title(self, p):
        if p.box in self.pages:
            host = p.scope[1] if p.site and p.scope else ("Internets" if p.portal else "New tab")
            title = host
            if p.caption.get_text() != title:
                p.caption.set_text(title)
                p.caption.set_tooltip_text(host)

    def switched(self, book, box, index):
        previous = self.current()
        if previous:
            previous.upgrade_click = None
            previous.timing.popdown()
            previous.options.popdown()

    def remove(self, p):
        if p.box not in self.pages:
            return
        if len(self.pages) == 1:
            self.window.destroy()
            return
        self.pages.pop(p.box)
        p.close()
        self.book.remove_page(self.book.page_num(p.box))
        p.box.destroy()

    def finish(self, *_):
        for page in list(self.pages.values()):
            page.close()
        self.pages.clear()
        self.gate.close()
        Gtk.StyleContext.remove_provider_for_screen(Gdk.Screen.get_default(), self.css)
        if not self.managed:
            Gtk.main_quit()

    def keys(self, window, event):
        page = self.current()
        if not page:
            return False
        key = Gdk.keyval_name(event.keyval)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if key == "t":
                self.add()
                return True
            if key == "w":
                self.remove(page)
                return True
            if key in ("Tab", "ISO_Left_Tab", "Page_Down", "Page_Up"):
                delta = -1 if key in ("ISO_Left_Tab", "Page_Up") or event.state & Gdk.ModifierType.SHIFT_MASK else 1
                self.book.set_current_page((self.book.get_current_page() + delta) % len(self.pages))
                return True
            if key in tuple("123456"):
                self.book.set_current_page(int(key) - 1)
                return True
        return page.keys(window, event)


if __name__ == "__main__":
    focus = sys.argv[1:] == ["--focus-address"]
    initial = sys.argv[1] if not focus and len(sys.argv) > 1 else None
    browser = WebTabs(initial, quick=focus or bool(initial and initial != HOME))
    Gtk.main()
