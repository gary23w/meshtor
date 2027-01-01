"""A local start page and one disposable site view. No browser profile on disk."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import os
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit
import sys
import subprocess

os.environ["TZ"] = "UTC"
# Set these before importing WebKit or starting a renderer. Site permissions
# never enable native code generation, WebAssembly or remote inspection.
os.environ["JSC_useJIT"] = "false"
os.environ["JSC_useWasm"] = "false"
for _name in ("WEBKIT_INSPECTOR_SERVER", "WEBKIT_INSPECTOR_HTTP_SERVER",
              "WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS"):
    os.environ.pop(_name, None)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import appearance
import desktop_print
from rendering import accelerated
COMPOSITE = accelerated()
if not COMPOSITE:
    os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"

# Batch GTK's toolbar drawing on virtual displays. WebKit's page compositor
# makes its own acceleration decision. Leave the environment of child apps alone.
_local_paint = "GDK_RENDERING" not in os.environ and Path("/sys/module/virtio_gpu").exists()
if _local_paint:
    os.environ["GDK_RENDERING"] = "image"
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit2 as WK
import feedback
if _local_paint:
    del os.environ["GDK_RENDERING"]
from destinations import DASH, GARRETT, HOME, address, portal_address, site_key, site_policy, site_route, verification_frame, viewport

GLib.set_prgname("MeshTorWeb")


def start_sites():
    """Use only the on-image catalog. No favicon lookups, suggestions or probes."""
    catalog = Path(__file__).with_name("browser") / "sites.json"
    sites = {row["name"]: row for row in json.loads(catalog.read_text())}
    return {name: address(sites[name]["url"]) for name in
            ("DuckDuckGo", "The Guardian", "Tor Project", "Ahmia", "BBC News", "SecureDrop")}


# Use DuckDuckGo's server-rendered form on its exact v3 service. The full
# search shell can finish loading without ever rendering search results.
SHORTCUTS = start_sites()
SEARCH_PAGE = SHORTCUTS["DuckDuckGo"]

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
    DownloadAttribute FileSystem FileSystemHandleSerialization FileSystemWritableStream
    WebShareFileAPI DOMPasteAccessRequests DOMPasteAllowed CustomPasteboardData
    LocalFileContentSniffing XSLT CSSSelectorJITCompiler WirelessPlaybackTargetAPI
    MediaControlsContextMenus LinkPreload
""".split())

# Only web documents, text and common raster images can replace the page.
# Embedded resources (including opt-in video) still use the site's CSP.
DOCUMENT_TYPES = frozenset({
    "text/html", "application/xhtml+xml", "text/plain", "application/json", "text/json",
    "image/png", "image/jpeg", "image/gif", "image/webp", "image/avif",
})


def inline_response(decision):
    """Reject files before WebKit can dispatch them to its download manager."""
    if not decision.is_mime_type_supported():
        return False
    response = decision.get_response()
    headers = response.get_http_headers()
    disposition = headers.get_list("Content-Disposition") if headers is not None else None
    if disposition is not None:
        # Soup combines duplicate headers with commas. Reject ambiguity and
        # unknown disposition types even if the MIME type looks like HTML.
        if "," in disposition or disposition.partition(";")[0].strip().lower() != "inline":
            return False
    return (not decision.is_main_frame_main_resource()
            or (response.get_mime_type() or "").lower() in DOCUMENT_TYPES)


def matches_site(uri, scope):
    try:
        return bool(uri) and site_key(uri) == scope
    except ValueError:
        return False


def block_download(_context, download):
    # This also covers downloads with no response policy event or live tab.
    # Never let WebKit choose its default destination, even during cancellation.
    download.connect("decide-destination", lambda *_: True)
    download.cancel()


def guarded_policy(view, decision, kind, handler, *args):
    # An unhandled signal or a Python exception otherwise falls through to
    # WebKit's default policy. Allow only decisions the application recognizes.
    try:
        if kind in (WK.PolicyDecisionType.NAVIGATION_ACTION, WK.PolicyDecisionType.NEW_WINDOW_ACTION,
                    WK.PolicyDecisionType.RESPONSE) and handler(view, decision, kind, *args):
            return True
    except Exception as error:
        # Keep site addresses and response data out of diagnostics.
        print("Web blocked a policy error", type(error).__name__, file=sys.stderr)
    decision.ignore()
    return True


def suppress_dialog(_view, dialog):
    # Do not let a site impersonate browser prompts or trap someone on exit.
    if dialog.get_dialog_type() == WK.ScriptDialogType.BEFORE_UNLOAD_CONFIRM:
        dialog.confirm_set_confirmed(True)
    return True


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


@lru_cache(maxsize=1)
def blocked_features():
    # Engine metadata is immutable for this process. Never cache a site's
    # settings, route, view, data manager or browsing context here.
    features = WK.Settings.get_all_features()
    return tuple(item for i in range(features.get_length())
                 if (item := features.get(i)).get_identifier() in BLOCKED_FEATURES)


def make_view(local, proxy_uri=None, scripts=False, reading=False, third_party=False, *, account=None, origin=None):
    if not local and not proxy_uri:
        raise RuntimeError("No private site route")
    # Never share the portal's loopback exception, renderer or script bridge.
    manager = WK.WebsiteDataManager.new_ephemeral()
    context = WK.WebContext(website_data_manager=manager, time_zone_override="UTC")
    context.set_sandbox_enabled(True)
    if not context.get_sandbox_enabled() or not context.is_ephemeral():
        raise RuntimeError("Private browsing unavailable")
    context.connect("download-started", block_download)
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
    # On VirtIO, the local dashboard can keep submitting frames to the
    # shared GPU after other windows cover it. Keep acceleration for sites.
    local_vm = local and Path("/sys/module/virtio_gpu").exists()
    settings.set_hardware_acceleration_policy(
        WK.HardwareAccelerationPolicy.ALWAYS if COMPOSITE and not account and not local_vm
        else WK.HardwareAccelerationPolicy.NEVER)
    settings.set_enable_webgl(False)
    settings.set_enable_webrtc(False)
    settings.set_enable_media_stream(False)
    settings.set_enable_media(False)
    settings.set_enable_webaudio(False)
    settings.set_enable_page_cache(False)
    settings.set_allow_file_access_from_file_urls(False)
    settings.set_allow_universal_access_from_file_urls(False)
    settings.set_allow_top_navigation_to_data_urls(False)
    settings.set_enable_developer_extras(False)
    settings.set_disable_web_security(False)
    settings.set_javascript_can_open_windows_automatically(False)
    settings.set_javascript_can_access_clipboard(False)
    if local:
        view = WK.WebView(web_context=context, settings=settings)
        color = Gdk.RGBA()
        color.parse(appearance.resolve(appearance.read()).bg)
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
        for feature in blocked_features():
            settings.set_feature_enabled(feature, False)
        view = WK.WebView(web_context=context, settings=settings,
                          default_content_security_policy=site_policy(scripts, reading, third_party,
                                                                      account=account, origin=origin))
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
    view.connect("print", lambda *_: True)
    if not local:
        # Only the separate built-in portal can import a local file.
        view.connect("run-file-chooser", cancel)
        view.connect("script-dialog", suppress_dialog)
        view.drag_dest_unset()
        view.drag_source_unset()
    # Never expose WebKit's generic navigation, file or application actions.
    view.connect("context-menu", lambda *_: True)
    if account:
        text_menu(view)
    return view


def text_menu(view, *, links=False, open_tab=None):
    # The live image can deliver a secondary click without WebKit ever
    # emitting context-menu. Handle the gesture in GTK in all three views.
    link = None

    def target(_, hit=None, *args):
        nonlocal link
        link = None
        if hit is not None and hit.context_is_link():
            try:
                link = address(hit.get_link_uri())
            except ValueError:
                pass

    def popup(_, event):
        pointer = event.type == Gdk.EventType.BUTTON_RELEASE
        if pointer:
            if event.button != 3:
                return False
        elif not (event.keyval == Gdk.KEY_Menu or
                  event.keyval == Gdk.KEY_F10 and event.state & Gdk.ModifierType.SHIFT_MASK):
            return False
        view.grab_focus()
        menu = Gtk.Menu()
        menu.attach_to_widget(view, None)

        def add(label, callback):
            item = Gtk.MenuItem.new_with_label(label)
            item.connect("activate", lambda *_: callback())
            menu.append(item)

        if pointer and link:
            uri = link
            if open_tab:
                add("Open link in new tab", lambda: open_tab(view, uri))
            add("Copy link address", lambda: view.get_clipboard(Gdk.SELECTION_CLIPBOARD).set_text(uri, -1))
            menu.append(Gtk.SeparatorMenuItem())
        for label, action in (("Cut", "Cut"), ("Copy", "Copy"), ("Paste", "Paste"),
                              ("Select all", "SelectAll")):
            add(label, lambda command=action: view.execute_editing_command(command))
        menu.connect("selection-done", lambda widget: widget.destroy())
        menu.show_all()
        if pointer:
            menu.popup_at_pointer(event)
        else:
            menu.popup_at_widget(view, Gdk.Gravity.CENTER, Gdk.Gravity.NORTH_WEST, event)
        return True

    if links:
        view.connect("mouse-target-changed", target)
        view.connect("load-changed", lambda *_: target(view))
    view.connect("button-release-event", popup)
    view.connect("key-press-event", popup)


def size_web_window(window):
    # A restored window needs room to move even at 1024x768 or 800x600.
    display = window.get_display()
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    area = monitor.get_workarea()
    window.set_default_size(min(1000, area.width * 4 // 5), min(660, area.height * 4 // 5))
    window.maximize()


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

    def awaiting_route(self):
        return any(p.waiting is True and p.initial for p in self.pages)

    def snapshot(self, wait):
        # Preferences can reside on slow storage. Read them once per window
        # on the existing worker, with no GTK or WebKit objects on that thread.
        return self.read(wait), appearance.read(), desktop_print.active(), appearance.personal()

    def refresh(self):
        self.timer = None
        if not self.pending and self.pages:
            self.pending = True
            batch = tuple(self.pages)
            self.pool.submit(self.snapshot, self.awaiting_route()).add_done_callback(
                lambda f: GLib.idle_add(self.result, f, batch))
        return False

    def result(self, future, batch):
        self.pending = False
        if not self.pages:
            return False
        snapshot = (None, None, None, None) if future.cancelled() or future.exception() else future.result()
        for page in batch:
            if page in self.pages:
                page.gate_result(*snapshot)
        if self.pages.difference(batch):
            # Tabs opened during a probe need a fresh decision.
            self.refresh()
        elif self.pages:
            now = GLib.get_monotonic_time()
            starting = any(not p.portal and not p.enabled and now - p.started < 45_000_000
                           for p in self.pages)
            # The hub waits for readiness in the worker thread. Keep a small
            # backoff for a busy or older hub that returns immediately.
            self.timer = GLib.timeout_add(60 if self.awaiting_route() else 275 if starting else 1800,
                                          self.refresh)
        return False

    def close(self):
        self.pages.clear()
        self.cancel_timer()
        self.pool.shutdown(wait=False, cancel_futures=True)


class PrivateKeys:
    """User-initiated editing on Garrett's one-time setup document only."""
    ORIGIN = "https://" + GARRETT
    # The isolated world returns only a boolean. The keys stay inside WebKit
    # until the user explicitly copies a selection to the desktop clipboard.
    CHECK = """(() => {
        if (location.origin !== 'https://agent.garrettstimpson.ca' ||
            location.pathname !== '/login/private' || window !== window.top) return false;
        const sign = document.querySelector('code#new-key');
        const recovery = document.querySelector('code#new-recovery');
        const input = document.querySelector('input#confirm-key[type=password]:enabled');
        if (![sign, recovery, input].every(e => e && e.getClientRects().length)) return false;
        %s
        return true;
    })()"""
    SELECT = """const range = document.createRange();
        range.selectNodeContents(%s);
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        if (selection.isCollapsed) return false;"""
    ACTIONS = (
        ("Copy sign-in key", "Copy", SELECT % "sign"),
        ("Copy recovery key", "Copy", SELECT % "recovery"),
        ("Paste to confirm", "Paste", "input.focus(); if (document.activeElement !== input) return false;"),
    )

    @classmethod
    def trusted(cls, uri):
        try:
            return (isinstance(uri, str) and address(uri) == uri
                    and uri.partition("?")[0] == cls.ORIGIN + "/login/private" and "#" not in uri)
        except ValueError:
            return False

    def __init__(self, frame):
        self.row = Gtk.Box(spacing=8, margin=6)
        frame.pack_start(self.row, False, False, 0)
        self.view = self.ticket = None
        for title, command, script in self.ACTIONS:
            action = Gtk.Button(label=title)
            action.set_focus_on_click(False)
            action.connect("clicked", lambda _, c=command, js=script: self.perform(c, js))
            self.row.pack_start(action, False, False, 0)
            action.show()
        self.row.set_no_show_all(True)

    def attach(self, view):
        view.connect("load-changed", self.changed)
        view.connect("destroy", self.clear)
        view.connect("notify::uri", self.check_uri)

    def check_uri(self, view, *_):
        if not self.trusted(view.get_uri()):
            self.clear(view)

    def clear(self, view):
        if self.view == view:
            self.view = self.ticket = None
            self.row.hide()

    def changed(self, view, event):
        self.clear(view)
        if event == WK.LoadEvent.FINISHED and self.trusted(view.get_uri()):
            self.view = view
            self.perform()

    def perform(self, command=None, script=""):
        view = self.view
        if not view or not self.trusted(view.get_uri()) or view.is_loading():
            return
        if command:
            if not self.row.get_mapped() or not view.get_mapped():
                return
            view.grab_focus()
        ticket = self.ticket = object()

        def ready(current, result):
            if (ticket is not self.ticket or current != self.view or current.is_loading()
                    or not self.trusted(current.get_uri())):
                return
            try:
                allowed = current.evaluate_javascript_finish(result).to_boolean()
            except GLib.Error:
                allowed = False
            if not allowed:
                self.clear(current)
            elif not command:
                self.row.show()
            elif self.row.get_mapped() and current.get_mapped() and current.has_focus():
                current.execute_editing_command(command)

        view.evaluate_javascript(self.CHECK % script, -1, "MeshTorKeySelection", None, None, ready)


class SiteHistory:
    """Remember only GET destinations when an isolated WebKit view is retired."""
    LIMIT = 32

    def __init__(self):
        self.past = deque(maxlen=self.LIMIT)
        self.future = deque(maxlen=self.LIMIT)
        # A form submission may use the same URL as an earlier GET.
        self.items = {}
        self.begin()

    def begin(self):
        self.saw_response = False
        self.response = None

    def received(self, decision):
        self.saw_response = True
        self.response = None
        if decision.get_request().get_http_method() != "GET":
            return
        try:
            uri = address(decision.get_response().get_uri())
            parts = urlsplit(uri)
            if (parts.fragment or parts.hostname == GARRETT
                    or any(k.lower() in {"token", "state", "code", "access_token", "key", "password"}
                           for k, _ in parse_qsl(parts.query, keep_blank_values=True, max_num_fields=64))):
                return
            self.response = uri
        except ValueError:
            pass

    def restorable(self, response):
        if not self.response or response.get_status_code() != 200:
            return False
        headers = response.get_http_headers()
        if headers is None:
            return False
        control = (headers.get_list("Cache-Control") or "").lower()
        return "no-store" not in control and "no-cache" not in control

    def committed(self, view):
        item = view.get_back_forward_list().get_current_item()
        if item:
            # WebKit restores a live history entry without a response event.
            # Retain only this exact previously approved GET. An actual
            # response, including a POST to the same URL, always supersedes it.
            if (not self.saw_response and item in self.items
                    and self.items[item] == item.get_uri() == view.get_uri()
                    and view.get_settings().get_enable_page_cache()):
                return
            self.items.pop(item, None)
            if self.response and item.get_uri() == self.response:
                self.items[item] = self.response
                if len(self.items) > self.LIMIT:
                    del self.items[next(iter(self.items))]
        self.begin()

    def archive(self, view, backward=False):
        # Nearest item goes on top. Preserve the order of native entries
        # when crossing multiple sites in either direction.
        listing = view.get_back_forward_list()
        urls = []
        for i in range(self.LIMIT):
            item = listing.get_nth_item(i if backward else -i)
            if not item:
                break
            if item in self.items and item.get_uri() == self.items[item]:
                urls.append(self.items[item])
        (self.future if backward else self.past).extend(reversed(urls))

    def release(self):
        self.begin()
        self.items.clear()


class Browser:
    # A pack exists only for the explicit one-time opening from the portal.
    image_pack = image_sheet = prepared_style = None

    def __init__(self, initial, quick=False, tabs=None):
        self.tabs = tabs
        self.closed = False
        self.quick_panel = self.portal = None
        self.history = SiteHistory()
        self.queued_at = self.route_at = self.navigation_at = None
        self.clock_start = self.first_document = self.page_finished = None
        self.wait_source = None
        self.location_source = None
        self.generation = None
        self.enabled = False
        self.waiting = False
        self.initial = self.initial_timer = None
        self.site = None
        self.zoom_level = 1.0
        self.scope = self.owner = self.watch = self.pending = None
        self.upgrade_link = self.upgrade_click = None
        self.preparing = self.pending_key = None
        self.scripts = False
        self.account_route = False
        # Permissions belong to one scheme and host in this tab only.
        self.allow_scripts = self.third_party = False
        self.images = True
        self.reading = False
        self.rounded = bool(tabs and tabs.managed)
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
        self.window = tabs.window if tabs else Gtk.Window(title="Web", role="web")
        if not tabs:
            feedback.watch(self.window)
            size_web_window(self.window)
            self.window.connect("destroy", self.close)
            self.window.connect("key-press-event", self.keys)
            self.window.add(box)
        bar = Gtk.Box(spacing=5, name="toolbar")
        box.pack_start(bar, False, False, 0)
        if self.chrome.palette is None:
            self.style(appearance.read(), desktop_print.active())

        def button(icon, title, action):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.SMALL_TOOLBAR) if icon else Gtk.Button(label=title)
            b.get_accessible().set_name(title)
            b.set_focus_on_click(False)
            if icon:
                feedback.hint(b, title)
            b.connect("clicked", lambda _: action())
            bar.pack_start(b, False, False, 0)
            return b

        self.back = button(None, "Back", self.previous)
        self.forward = button(None, "Forward", self.next_page)
        self.loading = False
        self.refresh = button("view-refresh-symbolic", "Reload (Ctrl+R)",
                              lambda: self.stop() if self.loading else self.reload())
        button("loom-home-symbolic", "Internets · close site (Alt+Home)", self.home)
        self.entry = Gtk.Entry()
        self.entry.get_accessible().set_name("Address, Ctrl+L")
        self.entry.set_width_chars(12)
        self.entry.set_placeholder_text("Enter an HTTPS or .onion address" if tabs and tabs.managed else
                                        "Enter an HTTPS or .onion address, or type a search")
        self.entry.connect("activate", self.enter)
        self.entry.connect("changed", self.edited)
        self.entry.connect("changed", self.cancel_initial)
        bar.pack_start(self.entry, True, True, 2)
        if not (tabs and tabs.managed):
            for icon, command, key in (("edit-copy-symbolic", "Copy", "C"),
                                       ("edit-paste-symbolic", "Paste", "V")):
                edit = button(icon, f"{command} (Ctrl+{key})", lambda cmd=command: self.edit(cmd))
                edit.set_focus_on_click(False)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(16, 16)
        bar.pack_start(self.spinner, False, False, 0)
        self.spinner.get_accessible().set_name("Loading page")
        self.shield = Gtk.MenuButton(name="shield")
        feedback.hint(self.shield, "Page settings  ·  F10")
        self.shield.get_accessible().set_name("Page settings, F10")
        chip = Gtk.Box(spacing=6)
        chip.pack_start(Gtk.Image.new_from_icon_name("loom-settings-symbolic", Gtk.IconSize.MENU), False, False, 0)
        self.mode = Gtk.Label(label="Page")
        chip.pack_start(self.mode, False, False, 0)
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
            feedback.hint(item, tip)
            item.connect("toggled", lambda box: None if self.syncing else fn(box))
            panel.pack_start(item, False, False, 0)
            return item

        zoom_row = Gtk.Box(spacing=7)
        zoom_row.pack_start(Gtk.Label(label="Zoom", xalign=0), True, True, 6)
        for text, step, tip in (("−", -.1, "Zoom out"), ("100%", 0, "Reset zoom"), ("+", .1, "Zoom in")):
            control = Gtk.Button(label=text)
            control.get_accessible().set_name(tip)
            feedback.hint(control, tip)
            control.connect("clicked", lambda _, n=step: self.zoom(n))
            if not step:
                self.scale = control
            zoom_row.pack_start(control, False, False, 0)
        panel.pack_start(zoom_row, False, False, 2)
        self.pictures = choice("Show images", "Load images in this tab  ·  Ctrl+I", self.images_changed)
        self.reader = choice("Text only", "Local formatting without images, scripts or forms  ·  Ctrl+Shift+R",
                             self.reading_changed)
        if not self.rounded:
            self.size_option = choice("Round page size for privacy",
                                      "Use common page dimensions with margins in this tab",
                                      self.size_changed)
        panel.pack_start(Gtk.Separator(), False, False, 5)
        self.toggle = choice("JavaScript and media", "Allow scripts and user-initiated media on this site",
                             lambda box: self.permission("allow_scripts", box))
        self.third = choice("Third-party HTTPS resources", "Some sites use other servers for styles, images and scripts",
                            lambda box: self.permission("third_party", box))
        self.summary = Gtk.Label(xalign=0, wrap=True, max_width_chars=36)
        panel.pack_start(self.summary, False, False, 2)
        self.fresh = Gtk.Button(label="New private session")
        feedback.hint(self.fresh, "Clear site data and permissions and request a new Tor isolation group.")
        self.fresh.connect("clicked", self.new_session)
        panel.pack_start(self.fresh, False, False, 4)
        panel.show_all()
        bar.pack_start(self.shield, False, False, 0)
        self.badge = Gtk.Button(label="LOCAL", name="route")
        self.badge.set_size_request(76, -1)
        feedback.hint(self.badge, "Connection and page speed  ·  F6")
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
        self.notice = Gtk.Label(wrap=True, xalign=0, selectable=True)
        self.alert.pack_start(self.notice, True, True, 4)
        self.search_button = Gtk.Button(label="Search DuckDuckGo")
        self.search_button.connect("clicked", self.search_terms)
        self.alert.pack_start(self.search_button, False, False, 0)
        self.upgrade_button = Gtk.Button(label="Check and install")
        self.upgrade_button.connect("clicked", self.upgrade_garrett)
        self.alert.pack_start(self.upgrade_button, False, False, 0)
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
        self.key_bar = None if tabs and tabs.managed else PrivateKeys(box)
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
        self.excerpt = Gtk.Label(wrap=True, xalign=0, selectable=True)
        self.excerpt.set_max_width_chars(44)
        self.excerpt.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.excerpt.set_ellipsize(Pango.EllipsizeMode.END)
        self.excerpt.set_lines(8)
        self.excerpt.set_no_show_all(True)
        column.pack_start(self.excerpt, False, False, 0)
        self.wait_box.pack_start(column, False, False, 0)
        self.wait_images = Gtk.Button(label="Skip images")
        self.wait_images.set_focus_on_click(False)
        self.wait_images.connect("clicked", self.toggle_wait_images)
        self.wait_box.pack_start(self.wait_images, False, False, 0)
        stop = Gtk.Button(label="Stop")
        stop.connect("clicked", lambda _: self.stop())
        self.wait_box.pack_start(stop, False, False, 0)
        stage.add_overlay(self.wait_box)
        self.wait_box.show_all()
        self.wait_images.hide()
        self.wait_box.set_no_show_all(True)
        self.wait_box.hide()
        self.outside = Gtk.Overlay()
        self.outside.add(Gtk.DrawingArea(name="shade"))
        self.outside.connect("get-child-position", self.position)
        self.views.add(self.outside)
        if quick:
            self.install_quick()
        elif tabs and not initial and not tabs.managed:
            # Map the address bar before the first WebKit process starts.
            self.quick_panel = Gtk.Label(label="Opening Internets…", name="quick")
            self.views.add(self.quick_panel)
            self.views.set_visible_child(self.quick_panel)
            GLib.idle_add(self.start_portal)
        else:
            self.install_portal()
        (box if tabs else self.window).show_all()
        self.update()
        if initial and initial != HOME:
            self.hold(initial)

    def start_portal(self):
        if not self.closed and self.portal is None:
            self.install_portal()
            self.update()
        return False

    def install_quick(self):
        # No webpage or JavaScript process is needed to start typing.
        self.quick_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, name="quick")
        self.views.add(self.quick_panel)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13,
                        halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.quick_panel.pack_start(panel, True, True, 0)
        panel.pack_start(Gtk.Label(label="Web", name="web-title"), False, False, 0)
        panel.pack_start(Gtk.Label(label="Press Ctrl+L to enter an HTTPS or onion address", name="web-tip"), False, False, 0)
        if not (self.tabs and self.tabs.managed):
            panel.pack_start(Gtk.Label(label="ONION SHORTCUTS", name="connection"), False, False, 4)
            links = Gtk.Grid(column_spacing=9, row_spacing=9, column_homogeneous=True, halign=Gtk.Align.CENTER)
            symbols = ("edit-find-symbolic", "text-x-generic-symbolic", "help-browser-symbolic",
                       "edit-find-symbolic", "text-x-generic-symbolic", "folder-symbolic")
            for i, (name, uri) in enumerate(SHORTCUTS.items()):
                item = Gtk.Button(label=name, name="onion-link", always_show_image=True)
                item.set_image(Gtk.Image.new_from_icon_name(symbols[i], Gtk.IconSize.MENU))
                feedback.hint(item, name + " · Onion service")
                item.connect("clicked", lambda _, target=uri: self.submit(target))
                links.attach(item, i % 3, i // 3, 1, 1)
            panel.pack_start(links, False, False, 0)
        start = Gtk.Button(label="Internets and onion library", name="open-internets")
        feedback.hint(start, "Alt+Home")
        start.connect("clicked", lambda *_: self.home())
        start.set_halign(Gtk.Align.CENTER)
        panel.pack_start(start, False, False, 8)
        self.views.set_visible_child(self.quick_panel)
        self.quick_panel.show_all()
        self.started = GLib.get_monotonic_time()
        self.chrome.gate.attach(self)

    def gate_result(self, data, theme, custom=None, personal=None):
        if self.closed or (self.portal and not self.initial):
            return
        if theme is not None:
            self.style(theme, custom, personal)
        if data:
            self.network(data["generation"], data["web"], data["waiting"])
        elif self.generation:
            # A failed control request can never open a site.
            self.network(self.generation, False, False)
        if not self.portal and not self.closed:
            self.route_badge()

    def install_portal(self):
        if not self.initial:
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
        if self.initial:
            label = "Waiting for Tor access…"
        elif self.pending:
            label = "Setting up the site connection…"
        elif self.site:
            label = "Tor site session"
            label += "\nScripts " + ("enabled" if self.scripts else "blocked")
            label += "\nImages " + ("enabled" if self.images and not self.reading else "blocked")
        else:
            label = "Local page"
        if self.clock_start is not None and (self.site or self.pending):
            label += "\n\nElapsed for this page"
            if self.route_at is not None:
                if self.route_at != self.clock_start:
                    label += "\nRoute requested    " + self.elapsed(self.route_at)
                label += "\nSent to WebKit      " + self.elapsed(self.navigation_at)
            label += "\nFirst document      " + self.elapsed(self.first_document)
            label += "\nPage finished         " + self.elapsed(self.page_finished)
            label += "\n\nTimings stay in this tab."
        self.timing_label.set_text(label)
        if not self.timing.get_visible():
            self.timing.popup()

    def elapsed(self, when):
        if when is None:
            return "—"
        delta = max(0, when - self.clock_start)
        return f"{delta/1000:.0f} ms" if delta < 1_000_000 else f"{delta/1e6:.2f} s"

    def style(self, theme, custom, personal=None):
        personal = personal or appearance.personal()
        if (self.chrome.palette == theme and getattr(self.chrome, "custom", None) == custom
                and getattr(self.chrome, "personal", None) == personal):
            return
        self.chrome.palette = theme
        self.chrome.custom = custom
        self.chrome.personal = personal
        palette = desktop_print.palette(theme, custom, personal)
        self.window.set_icon_from_file(palette.app_icon("web"))
        bg, fg, line, panel = palette.bg, palette.accent, palette.edge, palette.panel
        self.chrome.css.load_from_data((appearance.gtk_css(palette) + f"""
            #toolbar button, #toolbar entry, #pages tab {{ transition:none; }}
            #pages, #pages header, #pages tabs {{ background:{bg}; color:{palette.text}; border:0; }}
            #pages tab {{ background:{bg}; color:{palette.muted}; padding:3px 10px; border:0; box-shadow:none; }}
            #pages tab:hover {{ background:{palette.raised if custom else line};color:{palette.text}; }}
            #pages tab:checked {{ background:{panel}; color:{palette.text}; box-shadow: inset 0 2px {fg}; }}
            #pages header > button {{ padding:4px 9px; }}
            #pages header button {{ padding:2px; min-width:20px; min-height:20px; background:transparent; border:0; box-shadow:none; color:{palette.text}; }}
            #pages header button:hover {{ background:{panel}; color:{fg}; }}
            #control {{ color:{fg};font:bold 12px 'DejaVu Sans'; }}
            #quick {{ background: {bg}; color: {palette.text}; }}
            #web-title {{ font: bold 36px '{palette.heading}'; }}
            #web-tip {{ font: {palette.pixels}px '{palette.face}';color:{palette.muted}; }}
            #connection {{ font: bold 12px 'DejaVu Sans Mono'; color:{fg};letter-spacing:1px; }}
            #open-internets {{ background:{panel};color:{fg};padding:10px 20px;border:1px solid {line}; }}
            #onion-link {{background:{panel};color:{palette.text};border:1px solid {line};padding:10px 11px;border-radius:2px;}}
            #onion-link image {{color:{fg};margin-right:5px;}}
            #onion-link:hover, #open-internets:hover {{ border-color:{fg}; }}
            #toolbar {{ padding: 6px 10px; background: {bg}; border-bottom: 1px solid {line}; }}
            #toolbar button {{ padding:5px; min-width:22px; min-height:20px; background: transparent; color: {palette.text}; border: 0; box-shadow: none; }}
            #toolbar button:hover:not(:disabled):not(:backdrop) {{ background: {panel}; color: {fg}; }}
            #toolbar button:checked {{ background: {fg}; color: {bg}; }}
            #toolbar button:disabled {{ color: #949494; }}
            #toolbar entry {{ padding:2px 11px; border-radius:2px; background:{panel};color:{palette.text};border:1px solid {line}; }}
            #toolbar entry progress {{ background:transparent;border:0;box-shadow:inset 0 -2px {fg}; }}
            #toolbar entry selection {{ background:{fg}; color:{bg}; }}
            #toolbar entry:focus {{ border-color: {fg}; }}
            #shade {{ background: {bg}; }}
            #waiting {{ padding: 12px 16px; border-radius: 2px; color: {palette.text}; background: {panel}; border: 1px solid {line}; }}
            #waiting button {{ background: {bg}; color: {fg}; border: 1px solid {line}; }}
            #waiting button:hover {{ border-color: {fg}; }}
            #toolbar #shield {{ padding:5px 11px; border:0; background:transparent; box-shadow:none; color:{fg}; }}
            #toolbar #shield:hover, #toolbar #shield:active, #toolbar #shield:checked {{
                background:transparent; color:{palette.text};
            }}
            #web-options {{ background:{panel}; color:{palette.text}; border:1px solid {line}; }}
            #preferences button {{ background:{bg}; color:{fg}; padding:7px; border:1px solid {line}; }}
            #preferences button:disabled {{ color:#949494; }}
            #preferences checkbutton:hover {{ background:{line}; }}
            #preferences checkbutton {{ padding:5px; color:{palette.text}; }}
            #preferences checkbutton:disabled {{ color:#949494; }}
            #preferences checkbutton check:checked {{ background:{fg}; color:{bg}; border-color:{fg}; }}
            #preferences #site-title {{ color:{fg}; font:bold 15px 'DejaVu Sans'; }}
            #toolbar spinner {{ color: {fg}; }}
            #toolbar #route {{ color: {fg}; font: bold 12px 'DejaVu Sans Mono'; padding:3px 6px; }}
            #notice {{padding:6px 12px; background:{panel};color:{palette.text};}}
            #notice button {{padding:4px 9px; background:{bg};color:{fg};border:1px solid {line}; }}
            #notice button:hover {{border-color:{fg};}}
        """).encode())

    def size_changed(self, button):
        self.rounded = button.get_active()
        self.outside.queue_resize()

    def position(self, area, child, allocation):
        width, height = area.get_allocated_width(), area.get_allocated_height()
        w, h = viewport(width, height) if self.rounded else (width, height)
        allocation.x, allocation.y = (width - w) // 2, (height - h) // 2
        allocation.width, allocation.height = w, h
        return True

    def allow_restore(self):
        # Only a regular site's ephemeral context can keep a live history page.
        # A different origin or network drops the entire view and its lease.
        return bool(self.scope and self.scope[1] not in (GARRETT, DASH)
                    and self.scripts and not self.reading and not self.image_pack
                    and not self.account_route and not (self.tabs and self.tabs.managed))

    def attach(self, local, proxy=None):
        view = make_view(local, proxy, self.scripts, not local and self.reading, self.third_party,
                         origin=self.scope if not local and not (self.tabs and self.tabs.managed) else None)
        if not (self.tabs and self.tabs.managed):
            text_menu(view, links=not local, open_tab=self.new_tab if self.tabs else None)
        if not local:
            if self.allow_restore():
                view.get_settings().set_enable_page_cache(True)
            view.get_back_forward_list().connect("changed", self.history_changed)
            if self.key_bar and not self.reading and self.scope == ("https", GARRETT):
                self.key_bar.attach(view)
            view.get_settings().set_auto_load_images(self.images and not self.reading)
            if self.scope == ("https", "gary23w.github.io") and not (self.tabs and self.tabs.managed):
                view.connect("mouse-target-changed", self.upgrade_target)
                view.connect("button-release-event", self.upgrade_release)
        view.set_zoom_level(self.zoom_level)
        controller = view.get_find_controller()
        controller.connect("found-text", self.found)
        controller.connect("failed-to-find-text", lambda ctrl: self.found(ctrl, 0))
        view.connect("decide-policy", guarded_policy, self.decide, local)
        view.connect("load-failed", self.failed)
        view.connect("load-changed", self.changed)
        view.connect("web-process-terminated", self.crashed)
        if not local:
            view.connect("notify::uri", self.location_changed)
        view.connect("notify::is-loading", lambda *_: self.update())
        view.connect("notify::estimated-load-progress", self.progress)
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

    def edit(self, command):
        """Only act on the focused editor of this tab, after an explicit user action."""
        if self.tabs and self.tabs.managed:
            return False
        focus = self.window.get_focus()
        if focus is not None and focus is self.current():
            focus.execute_editing_command(command)
        elif focus is self.entry or focus is self.find:
            if command == "SelectAll":
                focus.select_region(0, -1)
            else:
                focus.emit(command.lower() + "-clipboard")
        else:
            return False
        return True

    def reading_changed(self, button):
        self.permission("reading", button)

    def permission(self, name, button):
        if name != "reading" and (not self.site or self.pending or self.reading
                                  or self.tabs and self.tabs.managed):
            return
        setattr(self, name, button.get_active())
        if self.reading:
            self.allow_scripts = False
        if not self.allow_scripts:
            self.third_party = False
        if self.site:
            self.restart()
        else:
            self.update()

    def images_changed(self, button):
        self.images = button.get_active()
        if self.site and not self.reading:
            if not self.images and self.site.get_opacity() > 0:
                # Images that already painted remain visible until a clean reload.
                self.restart()
                return
            # Before the first document arrives we can change this setting
            # in place. Keep the pending rendezvous and submitted GET intact.
            self.site.get_settings().set_auto_load_images(self.images)
        self.wait_images.set_label("Skip images" if self.images else "Show images")
        self.update()

    def toggle_wait_images(self, button):
        if (self.wait_box.get_visible() and button.get_visible()
                and self.first_document is None and not self.reading and not self.image_pack):
            self.pictures.set_active(not self.images)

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
            can_adjust = not (self.image_pack or self.account_route or self.tabs and self.tabs.managed)
            self.pictures.set_sensitive(not self.reading and (not self.pending or can_adjust))
            self.reader.set_sensitive(not self.pending)
            self.reader.set_active(self.reading)
            permitted = active and not self.pending and not self.reading and not (self.tabs and self.tabs.managed)
            self.toggle.set_sensitive(permitted)
            self.toggle.set_active(self.allow_scripts and not self.reading)
            self.third.set_sensitive(permitted and self.allow_scripts)
            self.third.set_active(self.third_party and self.allow_scripts and not self.reading)
            self.fresh.set_sensitive(active and not self.pending)
            self.summary.set_text(
                "Text only uses local styling. Scripts, images and forms are off." if self.reading else
                "Scripts can identify you. Access ends when you leave this site. File downloads stay blocked."
                if self.allow_scripts else "Scripts, third-party requests and file downloads are blocked."
                if active else "Open a site to change its permissions. File downloads are always blocked.")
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
        self.upgrade_offer = None
        self.upgrade_button.hide()
        self.notice.set_text(message)
        self.notice.set_visible(bool(message))
        self.search_button.hide()
        self.retry.set_visible(retry)
        self.alert.set_visible(bool(message))

    def message(self, _, result):
        if self.closed or not self.portal or not portal_address(self.portal.get_uri()):
            return
        data = json.loads(result.get_js_value().to_string())
        if "publicImages" in data:
            if (not self.generation or data.get("generation") != self.generation or
                    not self.enabled or self.site or self.pending or self.tabs and self.tabs.managed):
                return
            if self.reading or not self.images:
                self.tell("Enable images and leave text mode to use this pack.")
                return
            import webassets
            try:
                pack = webassets.prepare(data["publicImages"])
            except (TypeError, ValueError):
                self.tell("This asset pack is invalid or expired.")
                return
            self.open(pack[0] + "/", reset=True)
            if self.pending:
                self.image_pack = pack
            return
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
        self.style(data["theme"], desktop_print.active())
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
        self.queued_at = GLib.get_monotonic_time()
        self.initial_timer = GLib.timeout_add(45000, self.expire_initial)
        # A submitted address can wake on the gateway's reply even when
        # Internets is hidden or an idle tab has backed off its polling.
        self.chrome.gate.attach(self)
        self.tell()
        self.update()

    def cancel_initial(self, *_):
        if self.initial is None:
            return
        self.initial = None
        self.queued_at = None
        if self.portal:
            self.chrome.gate.detach(self)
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

    def upgrade_garrett(self, button):
        # The site can only offer an update. Require a separate native action
        # on the same active document before launching anything.
        offer = self.upgrade_offer
        self.tell()
        if (not offer or not self.enabled or self.closed or self.pending or self.reading
                or not self.site or self.site != offer[0] or self.site.get_main_resource() != offer[1]
                or not downloads_page(self.site.get_uri()) or not downloads_page(offer[1].get_uri())
                or (self.tabs and (self.tabs.managed or self.tabs.current() != self))
                or os.getuid() == 0 or os.getuid() != os.geteuid()):
            return
        # No shell, browser arguments, URI, or site-supplied package location.
        try:
            Gio.Subprocess.new(
                ["/usr/bin/python3", "-I", "-B", "/usr/local/lib/meshtor/garrett_update.py"],
                Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self.tell("Could not open the Agent Garrett updater.")

    def image_response(self, view, decision):
        # Fresh top-level GET only. No web message handler, TLS interception,
        # resource requests or per-visit peer lookups on the site's behalf.
        pack, self.image_pack = self.image_pack, None
        prepared, self.prepared_style = self.prepared_style, None
        if not (pack and self.enabled and self.images and not self.reading and
                not (self.tabs and self.tabs.managed) and self.submitted_get):
            return
        import webassets
        response = decision.get_response()
        request = decision.get_request()
        headers = response.get_http_headers()
        if (request.get_http_method() != "GET" or not headers or not webassets.allowed(
                pack, response.get_uri(), response.get_status_code(), response.get_mime_type(),
                headers.get_list)):
            return
        self.image_sheet = WK.UserStyleSheet.new(
            prepared or webassets.stylesheet(pack), WK.UserContentInjectedFrames.TOP_FRAME,
            WK.UserStyleLevel.USER, [pack[0] + "/*"], None)
        view.get_user_content_manager().add_style_sheet(self.image_sheet)

    def decide(self, view, decision, kind, local):
        expected = self.portal if local else self.site
        if self.closed or view != expected or (not local and not self.enabled):
            decision.ignore()
            return True
        if kind == WK.PolicyDecisionType.RESPONSE:
            main = decision.is_main_frame_main_resource()
            if not inline_response(decision):
                decision.ignore()
                if main and not local:
                    self.clear_wait()
                    self.submitted_get = False
                    self.image_pack = self.prepared_style = None
                    self.tell("File downloads are blocked. Web can only display pages and images.")
                return True
            if main:
                uri = decision.get_response().get_uri()
                matches = portal_address(uri) if local else matches_site(uri, self.scope)
                if not matches:
                    decision.ignore()
                    return True
            if main and not local and not (self.tabs and self.tabs.managed):
                self.history.received(decision)
                # A form, sensitive URL or non-cacheable response opts this
                # entire view out. Never re-enable it on a later navigation.
                if not self.history.restorable(decision.get_response()):
                    view.get_settings().set_enable_page_cache(False)
            if main and not local and self.image_pack:
                self.image_response(view, decision)
            decision.use()
            return True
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
            self.tell("Check for and install a signed Agent Garrett update through MeshTor?")
            self.upgrade_offer = (view, view.get_main_resource())
            self.upgrade_button.show()
            return True
        if (not popup and self.scripts and self.third_party
                and verification_frame(uri, temporary=not action.is_user_gesture()
                                       and not action.is_redirect() and bool(self.scope)
                                       and (view.get_uri() or "").startswith("https://"))):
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
        if popup and (not action.is_user_gesture() or action.is_redirect()
                      or action.get_navigation_type() != WK.NavigationType.LINK_CLICKED):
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

    def open(self, text, *, reset=False, hops=0, travelling=False):
        queued = self.queued_at if self.initial and self.initial == text else None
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
        if self.scope != scope or self.reading or (self.tabs and self.tabs.managed):
            self.allow_scripts = self.third_party = False
        scripts = self.allow_scripts
        account_route = (scope == ("https", GARRETT) and scripts and self.third_party
                         and not (self.tabs and self.tabs.managed)
                         and urlsplit(target).path.lstrip("/").partition("/")[0] in ("login", "auth", "oauth"))
        key = None
        if not (reset or hops or travelling or account_route or (self.tabs and self.tabs.managed)):
            key = (self.generation, scope, scripts, self.third_party, self.reading)
        # R can arrive well before the document. Keep the submitted GET alive
        # if Enter is pressed again. Reload and a real retry remain explicit.
        if (key and not self.pending and self.site and self.submitted_get and not self.retry_route
                and self.requested == target and self.scope == scope and self.scripts == scripts
                and self.site.is_loading()):
            return
        self.hops = hops
        self.tell()
        # Until R the gateway only knows the origin. Repeated Enter must
        # not restart a slow rendezvous. Only the last explicit submission
        # reaches WebKit, even if the route worker has not returned yet.
        if (self.pending and key and self.pending_key == key
                and (scope[1].endswith(".onion") or self.preparing == target)):
            if self.preparing != target:
                self.clear_wait()
                self.preparing = target
                self.wait_source = GLib.timeout_add(1200, self.show_wait)
            if self.entry.get_text() != target:
                self.entry.set_text(target)
            return
        if (self.site and self.scope == scope and not reset and not travelling and not self.pending
                and self.account_route == account_route
                and not self.retry_route and self.site.get_uri()):
            self.history.future.clear()
            self.load(target)
            return
        # A user retry gets a fresh lease with confirmed stream setup.
        # Do not penalize the initial public HTTPS visit or a different site.
        confirm = (target == self.requested and scope[0] == "https" and not scope[1].endswith(".onion")
                   and (self.retry_route or (reset and self.submitted_get)))
        if not (travelling or reset or hops):
            self.history.future.clear()
            if self.site:
                self.history.archive(self.site)
        self.drop_site()
        # Bind grants during route setup too. Repeated submissions to this
        # origin may reuse a pending lease, but a redirect starts restricted.
        self.scope = scope
        self.route_at = GLib.get_monotonic_time()
        self.clock_start = queued if queued is not None else self.route_at
        if self.entry.get_text() != target:
            self.entry.set_text(target)
        self.entry.set_position(0)
        self.views.set_visible_child(self.outside)
        self.preparing, self.pending_key = target, key
        if not (account_route or (self.tabs and self.tabs.managed)):
            self.wait_source = GLib.timeout_add(1200, self.show_wait)
        # Only start the submitted origin. Editing, opening a blank tab or
        # looking through the library must never generate network traffic.
        if account_route:
            # Regular Web can still load the provider's verification widget.
            # Only the separate, script-free account window handles Garrett callbacks.
            self.pending = self.pool.submit(site_route, self.generation, GARRETT, False, account=True)
        else:
            self.pending = self.pool.submit(site_route, self.generation, scope[1], scripts and self.third_party,
                                            443 if scope[0] == "https" else 80, confirm=confirm)
        self.update()
        self.pending.add_done_callback(
            lambda result: GLib.idle_add(self.ready, result, scope, scripts, account_route))

    def ready(self, result, scope, scripts, account_route=False):
        if result != self.pending:
            if not result.cancelled() and not result.exception():
                result.result()[0].close()
            return False
        try:
            self.owner, proxy = result.result()
            self.watch = GLib.io_add_watch(
                self.owner.fileno(), GLib.PRIORITY_DEFAULT,
                GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self.revoked)
            self.scope, self.scripts = scope, scripts
            self.account_route = account_route
            self.site = self.attach(False, proxy)
            # Account leases have no prepared first socket and send no R byte.
            # WebKit initiates the connection once the local proxy is ready.
            if account_route:
                target, self.preparing, self.pending = self.preparing, None, None
                self.pending_key = None
                self.load(target)
                return False
            # Start the isolated renderer during a confirmed onion rendezvous.
            # This empty world has no page, URL, history or network activity.
            if scripts and scope[1].endswith(".onion") and not (self.tabs and self.tabs.managed):
                self.site.evaluate_javascript("void 0", -1, "MeshTorWarm", None, None, None, None)
            if self.image_pack:
                import webassets
                # Build in parallel with Tor setup. Installation still needs
                # live response consent and is confined to the top frame.
                self.prepared_style = webassets.stylesheet(self.image_pack)
        except (OSError, RuntimeError, ValueError):
            self.home()
            self.tell("A private Tor connection is unavailable. Check Internets and try again.")
            return False
        # Keep the new renderer dark until its first document commits.
        # Progress and Stop belong in the toolbar, never over site content.
        return False

    def load(self, target):
        if self.requested is not None:
            self.route_at = None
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
        # A public HTTPS stream can still be connecting at this point.
        # This marker describes browser dispatch, never a circuit RTT.
        self.navigation_at = GLib.get_monotonic_time()
        self.site.load_uri(target)
        if self.timing.get_visible():
            self.route_details()
        self.update()

    def new_session(self, *_):
        self.history = SiteHistory()
        self.allow_scripts = self.third_party = False
        self.restart()

    def restart(self):
        self.options.popdown()
        if self.site:
            target = self.site.get_uri() or self.requested or self.preparing
            if target:
                self.open(target, reset=True)

    def revoked(self, *_):
        if self.preparing:
            try:
                reply = self.owner.recv(1)
            except BlockingIOError:
                return True
            except OSError:
                reply = b""
            target, self.preparing, self.pending = self.preparing, None, None
            self.pending_key = None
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

    def show_wait(self):
        self.wait_source = None
        if (self.closed or self.first_document is not None or self.wait_box.get_visible()
                or not (self.pending or self.site and self.site.is_loading())):
            return False
        # The first view is still blank. Leave focus in the address bar and
        # never cover a committed page or replace a publisher's excerpt.
        self.wait_text.set_text("Connecting over Tor…" if self.pending else "Waiting for the site…")
        self.wait_images.set_label("Skip images" if self.images else "Show images")
        self.wait_images.set_visible(not self.reading and not self.image_pack)
        self.wait_box.show()
        return False

    def clear_wait(self):
        if self.wait_source is not None:
            GLib.source_remove(self.wait_source)
            self.wait_source = None
        self.wait_box.hide()
        self.wait_images.hide()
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
        feedback.dismiss()
        if self.location_source is not None:
            GLib.source_remove(self.location_source)
            self.location_source = None
        self.history.release()
        self.image_sheet = self.image_pack = self.prepared_style = None
        self.preparing = self.pending_key = None
        self.hide_find()
        self.route_at = self.navigation_at = None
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
        self.account_route = False
        self.submitted_get = self.retry_route = False

    def close(self, *_):
        if self.closed:
            return
        self.closed = True
        self.cancel_initial()
        self.drop_site()
        self.history = SiteHistory()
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
        self.allow_scripts = self.third_party = False
        self.history = SiteHistory()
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
        self.back.set_sensitive(bool(self.history.past or self.site and self.site.can_go_back()))
        self.forward.set_sensitive(bool(self.history.future or self.site and self.site.can_go_forward()))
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
            feedback.hint(self.refresh, title)
            self.refresh.get_accessible().set_name(title)
            if busy:
                self.spinner.start()
            else:
                self.spinner.stop()
                self.entry.set_progress_fraction(0)
        self.sync_location()

    def location_changed(self, view, *_):
        # A scrolling page can replace its URL many times within one paint.
        # Only defer the entry repaint. Policy, key trust and history checks
        # stay synchronous, and a real load also updates the entry directly.
        if view == self.site and self.location_source is None and not self.closed:
            self.location_source = GLib.idle_add(self.flush_location, view, priority=GLib.PRIORITY_HIGH_IDLE)

    def flush_location(self, view):
        self.location_source = None
        if view == self.site and not self.closed:
            self.sync_location()
        return False

    def sync_location(self):
        if self.initial or self.pending or self.entry.is_focus():
            return
        shown = (self.site.get_uri() or self.requested or "") if self.site else ""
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
                self.open(self.requested, reset=True)
            else:
                self.site.reload()
        elif not self.pending and self.portal:
            self.portal.load_uri(HOME)
        elif not self.pending:
            self.entry.grab_focus()

    def history_changed(self, listing, added, removed):
        if self.site and self.site.get_back_forward_list() == listing:
            if added and listing.get_nth_item(-1):
                self.history.future.clear()
            self.update()

    def travel(self, backward):
        view = self.site
        if view and (view.can_go_back() if backward else view.can_go_forward()):
            (view.go_back if backward else view.go_forward)()
            return
        stack = self.history.past if backward else self.history.future
        if not stack or not self.enabled:
            return
        if view:
            self.history.archive(view, backward)
        self.open(stack.pop(), travelling=True)

    def previous(self):
        self.travel(True)

    def next_page(self):
        self.travel(False)

    def changed(self, view, event):
        if view == self.current():
            if not self.initial and event in (WK.LoadEvent.STARTED, WK.LoadEvent.COMMITTED):
                self.tell()
            if view == self.site:
                if event == WK.LoadEvent.STARTED:
                    feedback.dismiss()
                    self.history.begin()
                    if self.image_sheet is not None:
                        view.get_user_content_manager().remove_style_sheet(self.image_sheet)
                        self.image_sheet = None
                    self.upgrade_link = self.upgrade_click = None
                    self.link_list = (None, None, [])
                if event in (WK.LoadEvent.REDIRECTED, WK.LoadEvent.COMMITTED):
                    self.image_pack = self.prepared_style = None
                    self.submitted_get = False
                if event in (WK.LoadEvent.COMMITTED, WK.LoadEvent.FINISHED):
                    self.clear_wait()
                if event == WK.LoadEvent.COMMITTED:
                    # History and local documents can commit without a fresh
                    # response. Do not reveal a page outside this site's lease.
                    if not matches_site(view.get_uri(), self.scope):
                        self.drop_site()
                        self.allow_scripts = self.third_party = False
                        self.tell("Blocked a page outside this site's private connection.")
                        self.update()
                        return
                    self.history.committed(view)
                    view.set_opacity(1)
                now = GLib.get_monotonic_time()
                if event == WK.LoadEvent.STARTED and (self.page_finished or not self.clock_start):
                    self.clock_start, self.first_document, self.page_finished = now, None, None
                    self.route_at = self.navigation_at = None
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
        # Ignoring an attachment also interrupts the provisional load. Keep
        # the policy notice instead of inviting the user to retry the file.
        if error.matches(WK.policy_error_quark(), WK.PolicyError.FRAME_LOAD_INTERRUPTED_BY_POLICY_CHANGE):
            return True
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

    def keys(self, _, event):
        key = Gdk.keyval_name(event.keyval)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if key in ("c", "x", "v", "a") and not event.state & (Gdk.ModifierType.MOD1_MASK |
                                                               Gdk.ModifierType.SHIFT_MASK):
                return self.edit({"c":"Copy", "x":"Cut", "v":"Paste", "a":"SelectAll"}[key])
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
            {"Home": self.home, "Left": self.previous, "Right": self.next_page}[key]()
        elif key == "F10" and not event.state & Gdk.ModifierType.SHIFT_MASK:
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
        self.window = Gtk.Window(title="Web · Control" if managed else "Web",
                                 role="garrett-browser" if managed else "web")
        if managed:
            self.window.get_accessible().set_description("Browser tabs controlled by Agent Garrett")
        feedback.watch(self.window)
        size_web_window(self.window)
        self.window.connect("destroy", self.finish)
        self.window.connect("key-press-event", self.keys)
        self.pages = {}
        self.number = 0
        self.book = Gtk.Notebook(name="pages", scrollable=True, show_border=False)
        self.book.connect("switch-page", self.switched)
        self.window.add(self.book)
        more = Gtk.Button.new_from_icon_name("list-add-symbolic", Gtk.IconSize.BUTTON)
        feedback.hint(more, "New private tab  ·  Ctrl+T")
        more.get_accessible().set_name("New private tab")
        more.connect("clicked", lambda *_: self.add())
        self.book.set_action_widget(more, Gtk.PackType.END)
        if managed:
            notice = Gtk.Label(label="  GARRETT  ", name="control")
            feedback.hint(notice, "Garrett can use these tabs. Keep passwords in your own browser.")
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
            # Keep display restrictions. Never pass a script grant to a new tab.
            p.reading, p.images = source.reading, source.images
            p.generation = source.generation
            p.hold(initial)
        self.number += 1
        p.number = self.number
        self.pages[p.box] = p
        head = Gtk.Box(spacing=4)
        p.caption = Gtk.Label(xalign=0, width_chars=18, max_width_chars=24, ellipsize=2)
        head.pack_start(p.caption, True, True, 0)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        feedback.hint(close, "Close tab  ·  Ctrl+W")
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
                feedback.hint(p.caption, host)

    def switched(self, book, box, index):
        feedback.dismiss()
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
    Gdk.set_program_class("MeshTorWeb")
    focus = sys.argv[1:] == ["--focus-address"]
    initial = sys.argv[1] if not focus and len(sys.argv) > 1 else None
    browser = WebTabs(initial, quick=focus or bool(initial and initial != HOME))
    Gtk.main()
