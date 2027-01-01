"""Home, app search and desktop settings."""
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkPixbuf, GdkX11, Gio, GLib, Gtk, Pango

import accounts
import appearance
import desktop_print
import feedback
import rendering
import start_panel
from durable import save_preference
import wallpaper
from layout import DESKS
from window_roles import APPLICATIONS, terminal
from workbench import PACKS, TEMPLATES, Indicator, create_project, digest, installed_packs

HOME = Path.home()
PROJECTS = HOME / "Projects"
INSTALLED = Path("/etc/meshtor-installed").is_file()
BOOT = Path("/proc/cmdline").read_text().split()
OFFLINE = "meshtor.offline" in BOOT
SOURCE = "meshtor.source" in BOOT
DESTINATION = "meshtor.destination" in BOOT
PRIVATE = "meshtor.private" in BOOT or SOURCE or DESTINATION
OWNER = accounts.administrator()
# Match the local transport socket's owner check, including a live boot
# where the owner has not set a sudo password.
LINK_OWNER = os.getuid() in (0, 1000)
ORBIT = ["/usr/bin/python3", "-I", "/usr/local/lib/meshtor/orbit.py"]
NAV = (("Home", "loom-home-symbolic"), ("Applications", "loom-apps-symbolic"),
       ("Studio", "loom-studio-symbolic"), ("Software", "loom-software-symbolic"),
       ("Privacy", "loom-privacy-symbolic"), ("Shortcuts", "loom-keys-symbolic"),
       ("Settings", "loom-settings-symbolic"))
DEVICES = (("Display", "video-display-symbolic", "resolution screen refresh rate monitor scale sizing"),
           ("Graphics", "applications-graphics-symbolic", "gpu acceleration rendering buffering"),
           ("Sound", "audio-volume-high-symbolic", "volume mute audio speakers microphone"))


# Match the shipped utilities to the small, single-colour drawings in Home.
# Other desktop entries keep their icon themes and launch actions.
APP_GLYPHS = {app: glyph for app, (_, glyph) in APPLICATIONS.items()}
LAUNCHER_NAMES = {app + ".desktop": name for app, (name, _) in APPLICATIONS.items()}


def app_glyph(app):
    stem = (app.get_id() or "").removesuffix(".desktop")
    if stem in APP_GLYPHS:
        return "loom-" + APP_GLYPHS[stem] + "-symbolic"
    icon = app.get_icon()
    if isinstance(icon, Gio.ThemedIcon):
        theme = Gtk.IconTheme.get_default()
        for name in icon.get_names():
            if theme.has_icon(name):
                return name
    return "loom-apps-symbolic"


def row(space=9):
    return Gtk.Box(spacing=space)


def column(space=9):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space)


def pack(box, child, fill=False):
    box.pack_start(child, fill, fill, 0)
    return child


def style(widget, name):
    if isinstance(widget, Gtk.Button):
        widget.set_focus_on_click(False)
    widget.get_style_context().add_class(name)
    return widget


def label(title, css="muted", wrap=False):
    item = Gtk.Label(label=title, xalign=0, wrap=wrap)
    if wrap:
        item.set_max_width_chars(32)
        item.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    elif css != "key":
        item.set_ellipsize(Pango.EllipsizeMode.END)
    return style(item, css)


def glyph(name, size=18):
    theme = Gtk.IconTheme.get_default()
    if not theme.has_icon(name):
        name = "application-x-executable-symbolic"
    icon = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.BUTTON)
    icon.set_pixel_size(size)
    return icon


def button(title, action, icon=None, css="action"):
    item = style(Gtk.Button(), css)
    content = row(10)
    if icon:
        item.glyph = pack(content, glyph(icon))
    if title:
        pack(content, label(title, "caption"), True)
    item.add(content)
    item.get_accessible().set_name(title)
    item.connect("clicked", lambda _: action())
    return item


def grid(box, columns, items):
    g = Gtk.Grid(column_homogeneous=True, column_spacing=10, row_spacing=10)
    for i, item in enumerate(items):
        g.attach(item, i % columns, i // columns, 1, 1)
    return pack(box, g)


class AppResults:
    """Reuse buttons only while the current Applications page is open."""
    def __init__(self, box, columns):
        self.columns = columns
        self.empty = pack(box, label(""))
        self.empty.set_no_show_all(True)
        self.grid = grid(box, columns, [])
        self.cells = []
        self.count = 0

    def reset(self, items, loading):
        self.empty.set_visible(not items)
        if not items:
            self.empty.set_text("Loading applications…" if loading else "No matching apps. Open Software to add more.")
        for cell, _, _ in self.cells[len(items):self.count]:
            cell.hide()
            cell.action = None
        self.count = min(self.count, len(items))

    def put(self, i, title, action, icon):
        icon = icon or "application-x-executable-symbolic"
        if i == len(self.cells):
            cell = style(Gtk.Button(), "action")
            box = row(10)
            image = pack(box, glyph(icon))
            caption = pack(box, label(title, "caption"), True)
            cell.add(box)
            cell.connect("clicked", lambda b: b.action and b.action())
            self.grid.attach(cell, i % self.columns, i // self.columns, 1, 1)
            self.cells.append((cell, image, caption))
            box.show_all()
        cell, image, caption = self.cells[i]
        if image.get_icon_name()[0] != icon:
            image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        if caption.get_text() != title:
            caption.set_text(title)
        if cell.get_accessible().get_name() != title:
            cell.get_accessible().set_name(title)
        cell.action = action
        cell.show()
        self.count = i + 1


class Desktop:
    def __init__(self, session_renderer=None):
        self.window = Gtk.Window(title="Home")
        feedback.watch(self.window)
        self.window.set_role("MeshHome")
        self.window.stick()
        self.window.set_decorated(False)
        self.window.set_skip_taskbar_hint(True)
        self.window.set_skip_pager_hint(True)
        self.window.set_keep_above(True)
        screen = self.window.get_screen()
        self.custom = desktop_print.active()
        self.personal = appearance.personal()
        self.shield = appearance.shield()
        self.prefs = appearance.access()
        x, y, self.width, self.height = self.panel_geometry(screen)
        self.window.set_default_size(self.width, self.height)
        self.window.move(x, y)
        self.window.connect("delete-event", self.minimize)
        self.window.connect("focus-out-event", self.lost_focus)
        self.window.connect("key-press-event", self.keys)
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.device_reads = {}
        self.session_renderer = session_renderer
        self.home_backing = None
        self.home_display = None
        self.renderer_info = None
        self.source = Indicator()
        self.info = {}
        self.indicator_pending = False
        self.theme = None
        self.page = ""
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(screen, self.css, 700)
        self.apply(appearance.read())
        frame = style(row(0), "shell")
        self.window.add(frame)
        # Make the system actions reachable even on a short display with large text.
        self.side = pack(frame, Gtk.ScrolledWindow())
        self.side.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.rail = rail = style(column(3), "rail")
        self.side.add(rail)
        brand = pack(rail, style(row(8), "brand"))
        self.logo = pack(brand, Gtk.Image())
        self.icon()
        self.wordmark = pack(brand, label("MeshTor", "brandname"), True)
        self.nav = {}
        for name, icon in NAV:
            self.nav[name] = pack(rail, button(name, lambda n=name: self.go(n), icon, "nav"))
        pack(rail, column(), True)
        pack(rail, button("Customize", lambda: self.go("Settings", device="Loom"),
                          "preferences-color-symbolic", "nav"))
        pack(rail, button("Wi-Fi", lambda: self.term("wifi"), "loom-wifi-symbolic", "nav"))
        if INSTALLED:
            pack(rail, button("Lock", lambda: self.run("xset", "s", "activate"), "system-lock-screen-symbolic", "nav"))
        pack(rail, button("Shut down", self.power, "system-shutdown-symbolic", "nav"))
        main = pack(frame, column(0), True)
        bar = pack(main, style(row(12), "top"))
        self.location = pack(bar, label("Home", "heading"))
        self.location.set_size_request(-1, -1)
        self.search = pack(bar, Gtk.SearchEntry(), True)
        self.search.set_width_chars(6)
        self.search.set_placeholder_text("Search apps    Ctrl+K")
        self.search.get_accessible().set_name("Search applications")
        self.search.connect("changed", self.filter)
        self.search_pending = self.batch = None
        self.index_version = 0
        self.pending_open = None
        self.search.connect("activate", self.open_first)
        self.search.connect("stop-search", self.minimize)
        close = pack(bar, button("", self.minimize, "window-close-symbolic", "nav"))
        feedback.hint(close, "Close Start (Esc)")
        close.get_accessible().set_name("Close Start")
        self.scroll = pack(main, Gtk.ScrolledWindow(), True)
        self.scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.stack = Gtk.Stack(homogeneous=False, transition_type=Gtk.StackTransitionType.NONE)
        self.stack.set_margin_start(16 if self.compact else 24)
        self.stack.set_margin_end(16 if self.compact else 24)
        self.stack.set_margin_bottom(16)
        self.scroll.add(self.stack)
        self.cached = {}
        self.content = None
        self.scroll.get_child().set_focus_vadjustment(self.scroll.get_vadjustment())
        self.status = pack(main, style(row(10), "footer"))
        self.session = pack(self.status, label("Encrypted disk · Unlocked" if INSTALLED else
                                               "Live session · Owner" if OWNER else "Live session", "session"), True)
        self.indicator = pack(self.status, label("Starting", "fine"))
        self.indicator.set_no_show_all(True)
        self.apps = None
        self.monitor = Gio.AppInfoMonitor.get()
        self.monitor.connect("changed", self.refresh)
        self.index_apps()
        self.go("Home")
        screen.connect("size-changed", self.resolution)
        screen.connect("monitors-changed", self.resolution)
        frame.show_all()
        self.fit()
        GLib.timeout_add(1100, self.poll)

    def panel_geometry(self, screen):
        # Work in one monitor's bounds, not the union of side-by-side outputs.
        display = self.window.get_display()
        primary = display.get_primary_monitor() or display.get_monitor(0)
        monitor = primary
        if display.get_n_monitors() > 1:
            pointer = display.get_default_seat().get_pointer()
            if pointer:
                _, px, py = pointer.get_position()
                monitor = display.get_monitor_at_point(px, py) or primary
        rect = monitor.get_geometry()
        main = primary.get_geometry()
        auto = start_panel.scale_for(main.width, main.height, self.personal.scale)
        if getattr(self, "reported_scale", None) != auto:
            try:
                runtime = Path(start_panel.endpoint()).parent
                save_preference(runtime / "meshtor-scale", str(auto).encode())
                self.reported_scale = auto
            except OSError:
                pass
        self.scale = start_panel.scale_for(rect.width, rect.height, self.personal.scale)
        bar = start_panel.bar_height(auto)
        x, y, w, h = start_panel.geometry(rect.width, rect.height, scale=self.scale, panel=bar,
                                         top=bool(self.custom and self.custom["edge"] == "top"),
                                         compact=self.personal.compact)
        self.compact = w * 100 < 895 * self.scale or h * 100 < 640 * self.scale
        self.slim = w * 100 < 775 * self.scale
        self.tiny = w * 100 < 535 * self.scale
        return rect.x + x, rect.y + y, w, h

    def unit(self, n):
        return round(n * self.scale / 100)

    def fit(self):
        wide = self.prefs[0] or self.palette.pixels > 16 or self.palette.face in ("Cousine", "DejaVu Serif")
        self.wordmark.set_visible(not self.slim)
        self.location.set_visible(not self.slim)
        self.session.set_visible(not self.tiny or self.page == "Home")
        self.location.set_size_request(self.unit(118 if self.compact else 155) if not self.slim else -1, -1)
        self.search.set_placeholder_text("Search" if self.slim else "Search apps and settings    Ctrl+K")
        width = 62 if self.slim else (202 if wide else 168) if self.compact else (220 if wide else 190)
        self.rail.set_size_request(self.unit(width), -1)
        for item in self.rail.get_children():
            if isinstance(item, Gtk.Button):
                item.glyph.set_pixel_size(self.unit(20))
                item.get_child().get_children()[-1].set_visible(not self.slim)
                item.get_child().set_halign(Gtk.Align.CENTER if self.slim else Gtk.Align.FILL)
                item.set_tooltip_text(item.get_accessible().get_name() if self.slim else None)
        margin = self.unit(10 if self.slim else 16 if self.compact else 25)
        self.stack.set_margin_start(margin)
        self.stack.set_margin_end(margin)

    def resolution(self, screen, *, paint=True):
        # Preserve in-progress forms, verification jobs and selections.
        if paint:
            self.pool.submit(wallpaper.apply, self.palette, (screen.get_width(), screen.get_height()))
        x, y, self.width, self.height = self.panel_geometry(screen)
        self.apply(self.theme)
        if self.page in ("Home", "Shortcuts"):
            self.go(self.page)
        self.window.resize(self.width, self.height)
        self.window.move(x, y)

    def apply(self, name):
        self.theme = name
        # A layout change invalidates static screens. Preserve the active
        # page until go() replaces it, especially any in-progress form.
        for cached in getattr(self, "cached", {}).values():
            if cached != self.content:
                cached.destroy()
        if hasattr(self, "cached"):
            self.cached.clear()
        large, contrast = self.prefs
        self.custom = desktop_print.active()
        palette = desktop_print.palette(name, self.custom, self.personal)
        generated = self.custom or palette != appearance.THEMES[name] or self.scale != 100
        os.environ["GTK_THEME"] = (desktop_print.THEME if generated else palette.system_name) + ":dark"
        if contrast:
            palette = palette._replace(bg="#000000", panel="#080808", raised="#151515", edge="#f6f6f6",
                                       accent="#ffe151", secondary="#ffffff", text="#ffffff", muted="#ffffff")
        self.palette = palette
        if hasattr(self, "app_windows"):
            self.app_windows.theme(palette)
        bg, panel, raised, edge = palette.bg, palette.panel, palette.raised, palette.edge
        accent, fg, soft = palette.accent, palette.text, palette.muted
        size = max(12, palette.pixels - int(self.compact)) + (3 if large else 0)
        pad = 5 if self.slim else 7 if self.compact else 10
        font = palette.heading
        rules = appearance.gtk_css(palette) + f"""
        * {{font: {size}px '{palette.face}'; text-shadow:none;}}
        .shell {{border:1px solid {edge};}}
        .rail {{background:{panel}; padding:{pad}px;}}
        .brand {{padding:9px 5px 19px;}}
        .brandname {{font:bold {19 if self.compact else 22}px '{font}';color:{fg};}}
        .top {{padding:{pad+3}px {pad*2}px;}}
        entry {{min-height:29px;padding:3px 10px;}}
        checkbutton {{color:{fg};}}
        .footer {{padding:8px {pad*2}px;border-top:1px solid {edge};}}
        button {{padding:{pad}px;}}
        button.nav {{border:0;background:transparent;color:{soft};border-radius:7px;
                     padding:{5 if self.compact else 10}px {pad}px;}}
        button.nav.active {{color:{accent};background:{raised};}}
        button.nav.active label {{font-weight:bold;}}
        button.action image, button.desk image, .key, button.nav.active image {{color:{accent};}}
        .muted {{color:{soft};}}
        button.nav:hover, button.desk:hover, button.shortcut:hover {{background:{raised};color:{fg};}}
        button:active {{background:{raised};}}
        .binding, .hero {{background:{panel};border-radius:7px;}}
        .binding {{padding:7px 11px;}}
        .keytag, .number {{font:{max(11,size-2)}px 'DejaVu Sans Mono';color:{soft};}}
        .keytag {{border:1px solid {edge};border-radius:5px;padding:2px 6px;}}
        .heading {{font:bold {size+6}px '{font}';color:{fg};}}
        .title {{font:bold {size+(9 if self.compact else 16)}px '{font}';color:{fg};}}
        .session {{color:{soft};font:{max(11,size-1)}px '{palette.face}';}}
        .key {{font:bold {max(11,size-3)}px 'DejaVu Sans Mono';letter-spacing:1px;}}
        .waiting {{color:{palette.caution};}}
        .block {{font:bold {size+1}px '{palette.face}';color:{fg};}}
        .fine {{font:{max(11,size-1)}px '{palette.face}';color:{soft};}}
        button.primary {{background:{accent};border-color:{accent};color:{bg};}}
        button.primary:focus {{outline-color:{bg};}}
        button.primary:hover:not(:disabled) {{background:{fg};color:{bg};}}
        button.primary label {{font-weight:bold;}}
        button.assistant {{background:transparent;border:1px solid {edge};padding:8px 14px;}}
        button.assistant:hover {{border-color:{accent};}}
        button.assistant .caption {{font:bold {size+2}px '{font}';color:{fg};}}
        button.network {{background:{panel};border:0;padding:0;border-radius:7px;}}
        button.network:hover .title {{color:{accent};}}
        button.shortcut, button.tile {{border:0;border-radius:6px;
                                      background:transparent;padding:{6 if self.compact else 9}px {pad}px;}}
        button.shortcut image {{color:{palette.secondary if palette.variant == "standard" else accent};}}
        button.shortcut:focus, button.tile:hover {{background:{panel};}}
        button.shortcut:focus {{outline-width:1px;outline-offset:-1px;}}
        button.desk {{padding:6px {pad}px;}}
        button.action {{border-color:{panel};}}
        button.action:hover:not(:disabled) {{border-color:{accent};}}
        button.swatch {{padding:7px;}}
        .devices .hero, .route {{padding:{pad+4}px;}}
        .devices treeview.view {{background:{bg};color:{fg};}}
        .devices treeview.view:hover {{background:{raised};}}
        .devices treeview.view:selected {{background:{accent};color:{bg};}}
        .devices button:disabled, .devices switch:disabled {{opacity:0.55;}}
        .devices switch:checked, .devices scale highlight {{background:{accent};color:{bg};}}
        .devices switch slider {{background:{fg};}}
        .devices switch:checked slider {{background:{panel};}}
        .devices scale {{padding:10px;}}
        .devices scale trough, .devices scale highlight {{min-height:6px;border:0;border-radius:2px;padding:0;}}
        .devices scale trough {{background:{edge};}}
        .devices scale slider {{background:{fg};border:1px solid {bg};min-width:18px;min-height:18px;margin:-7px;}}
        .devices switch:focus, .devices scale:focus {{outline:2px solid {accent};}}
        """
        if self.scale != 100:
            rules = re.sub(r"(?<![.\d])(\d+)px", lambda match: str(self.unit(int(match[1]))) + "px", rules)
        self.css.load_from_data(rules.encode())
        if hasattr(self, "logo"):
            self.icon()
            self.fit()
            self.window.queue_draw()
        if self.page == "Settings":
            self.mark_theme()

    def icon(self):
        path = appearance.THEMES[self.theme].icon
        self.window.set_icon_from_file(path)
        size = self.unit(26 if self.compact else 32)
        self.logo.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(path, size, size))

    def later(self, job, ready):
        def done(result):
            if not result.cancelled():
                GLib.idle_add(ready, result.result())
        self.pool.submit(job).add_done_callback(done)

    def sync_home_backing(self):
        # A large GTK image upload on expose competes with VirGL swaps. Let
        # X11 retain Home without redirecting continuously changing GL apps.
        requested = rendering.retain_static(bool(self.session_renderer),
                                             os.environ.get("MESHTOR_ACCELERATED") == "1")
        if requested == self.home_backing:
            return
        if requested:
            window = self.window.get_window()
            if not hasattr(window, "get_xid"):
                return
            window.get_display().sync()
            self.home_display = wallpaper.retain_windows(window.get_xid())
        elif self.home_display:
            wallpaper.release_windows(self.home_display)
            self.home_display = None
        self.home_backing = requested

    def poll(self):
        if not self.window.get_visible():
            return True
        self.sync_home_backing()
        name = appearance.read()
        if name != self.theme or desktop_print.active() != self.custom:
            self.apply(name)
            if self.page == "Home":
                self.go("Home")
            self.window.move(*self.panel_geometry(self.window.get_screen())[:2])
        if not self.indicator_pending:
            self.indicator_pending = True
            self.later(self.source.read, self.update)
        return True

    def update(self, data):
        self.indicator_pending = False
        if data != self.info:
            self.info = data
            self.connection()

    def connection(self):
        n = self.info.get("peers", 0)
        ready = self.info.get("connected")
        private = self.info.get("private")
        web = self.info.get("web")
        title = ("Private Internet" if private else "Local mesh" if OFFLINE else
                 "Private mode" if PRIVATE else "Global mesh")
        peers = f"{n} direct peer" + ("" if n == 1 else "s")
        if SOURCE or DESTINATION:
            title = "Offline source" if SOURCE else "Offline destination"
            flag, note = "ISOLATED", "Networking is off. Run meshtor tfc in Terminal."
        elif OFFLINE:
            flag, note = "LAN ONLY", "Nearby peers can see your local IP."
        elif not ready:
            flag, note = "CONNECTING", "Waiting for Tor. Direct access is blocked."
        elif not web:
            flag, note = "WEB OFF", "This Internet allows peer traffic only."
        else:
            flag = "TOR READY"
            note = "Web and chat are available." if n else "You can browse while peers connect."
        def update_label(widget, value):
            if widget.get_text() != value:
                widget.set_text(value)

        screened = getattr(self, "shield", False) is True
        if screened:
            title, note = "Screen privacy", "Open Privacy to check your connection."
        update_label(self.indicator, "Screen privacy on" if screened else f"{peers} · {flag}")
        if self.page == "Privacy":
            update_label(self.route_state, f"{flag}  ·  {peers}")
            update_label(self.route_detail, (
                "Non-loopback traffic is blocked. Use the terminal for sealed files." if SOURCE or DESTINATION else
                "Local cable only. Nearby peers can see your LAN address." if OFFLINE else
                "Waiting for a confirmed Tor route. Apps cannot fall back to direct internet." if not ready else
                "This Internet allows peer traffic only. Public web access is off." if not web else
                "Web and DNS use your Tor gateway. A login can still identify you."))
            update_label(self.discovery, (
                "Offline file transfer. No peer discovery." if SOURCE or DESTINATION else
                "Global discovery is off. Peer links use timed cover." if OFFLINE or PRIVATE else
                "Global discovery is on. Peer links use timed cover."))

        if self.page == "Home":
            update_label(self.network, title)
            update_label(self.detail, note)
            ctx = self.flag.get_style_context()
            if not ready or OFFLINE or not web:
                ctx.add_class("waiting")
            else:
                ctx.remove_class("waiting")
            update_label(self.flag, "DETAILS HIDDEN" if screened else f"{flag} · {peers.upper()}")

    def message(self, title, text, confirm=False):
        dialog = Gtk.MessageDialog(title=title.rstrip("?"), transient_for=self.window, modal=True,
                                   icon=self.window.get_icon(),
                                   message_type=Gtk.MessageType.QUESTION if confirm else Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.YES_NO if confirm else Gtk.ButtonsType.OK,
                                   text=title)
        dialog.format_secondary_text(text)
        if confirm:
            dialog.set_default_response(Gtk.ResponseType.NO)
        result = dialog.run()
        dialog.destroy()
        return result == Gtk.ResponseType.YES

    def power(self):
        if self.message("Shut down?", "Shut down to lock the encrypted disk." if INSTALLED else
                        "Files, apps and settings in this live session will be lost.", True):
            self.run("systemctl", "poweroff")

    def logout(self):
        if getattr(self, "logging_out", False) or Gtk.grab_get_current():
            return
        self.logging_out = True
        try:
            note = ("The encrypted disk will stay unlocked." if INSTALLED else
                    "Sign in again as user with the password you set at startup.")
            if self.message("Log out to the text console?",
                            "All apps will close. Save your work first. " + note, True):
                self.end_session()
        finally:
            self.logging_out = False

    def end_session(self):
        # Only a physical double tap bypasses the button's confirmation.
        self.run("/usr/bin/python3", "-I", "-B", "/usr/local/lib/meshtor/display_modes.py", "--logout")

    def toggle(self):
        if self.window.get_visible():
            self.minimize()
            return
        name = appearance.read()
        if name != self.theme or desktop_print.active() != self.custom:
            self.apply(name)
        screen = self.window.get_screen()
        old_scale = self.scale
        x, y, width, height = self.panel_geometry(screen)
        if (width, height, self.scale) != (self.width, self.height, old_scale):
            self.resolution(screen, paint=False)
        self.go("Home")
        self.window.move(x, y)
        # A toggle arrives over a socket, outside the GTK event stream.
        # An old event time leaves keyboard focus on the previous application.
        self.window.show()
        timestamp = GdkX11.x11_get_server_time(self.window.get_window())
        self.window.present_with_time(timestamp)
        self.garrett.grab_focus()
        self.poll()

    def lost_focus(self, *_):
        # Let the window manager deliver focus to any child dialog or popover.
        def check():
            if (self.window.get_visible() and not Gtk.grab_get_current()
                    and not any(w.is_active() or (w.get_visible() and w.get_modal())
                                for w in Gtk.Window.list_toplevels())):
                self.minimize()
            return False
        GLib.timeout_add(120, check)
        return False

    def minimize(self, *_):
        if not getattr(self, "previewing", False):
            feedback.dismiss()
            self.pending_open = None
            self.window.hide()
        return True

    def run(self, *args):
        try:
            subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            self.minimize()
        except OSError:
            self.message("Unable to open", "Check that this program is installed.")

    def term(self, *cmd):
        self.run(*terminal(*cmd, palette=self.palette))

    def keys(self, _, event):
        name = Gdk.keyval_name(event.keyval)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if name == "l":
                self.run("/usr/local/bin/web", "--focus-address")
            elif name == "g":
                self.run("/usr/local/bin/agent-garrett")
            elif name == "m":
                self.run("/usr/local/bin/mail")
            elif name in ("k", "f"):
                self.search.grab_focus()
                self.search.select_region(0, -1)
            elif name == "Return":
                self.term()
            else:
                return False
        elif (self.page == "Shortcuts" and not self.search.is_focus()
              and name in ("Page_Up", "Page_Down", "Home", "End")):
            # The guide contains labels. Keep it keyboard-scrollable even
            # while the focus is on its navigation button.
            pos = self.scroll.get_vadjustment()
            step = pos.get_page_increment()
            pos.set_value({"Page_Up": pos.get_value() - step, "Page_Down": pos.get_value() + step,
                           "Home": pos.get_lower(), "End": pos.get_upper() - pos.get_page_size()}[name])
        elif name == "Escape":
            cancel = getattr(self.window.get_focus(), "cancel_choice", None)
            if cancel:
                cancel()
                return True
            self.minimize()
        elif self.page == "Home" and not self.search.is_focus() and name in tuple("123456"):
            self.shortcuts[int(name)-1].clicked()
        elif name == "F1":
            self.go("Privacy")
        else:
            return False
        return True

    def go(self, page, searching=False, device=None):
        feedback.dismiss()
        if self.batch:
            GLib.source_remove(self.batch)
            self.batch = None
        self.results = None
        if self.page != page:
            if self.page in self.nav:
                self.nav[self.page].get_style_context().remove_class("active")
            self.page = page
            self.location.set_text(page)
            self.indicator.set_visible(page != "Home")
            self.session.set_visible(not self.tiny or page == "Home")
            self.nav[page].get_style_context().add_class("active")
        if not searching:
            self.search.set_text("")
            self.pending_open = None
        if self.search_pending:
            GLib.source_remove(self.search_pending)
            self.search_pending = None
        # Bound retained widgets to two screens. Never cache searches,
        # app listings, project paths, verification jobs or settings.
        previous = self.content
        self.content = self.cached.get(page)
        if self.content is None:
            self.content = column(self.unit(9 if self.compact else 13))
            self.stack.add(self.content)
            {"Home": self.home, "Applications": self.applications, "Studio": self.studio,
             "Shortcuts": self.keyboard, "Settings": lambda: self.settings(device),
             "Privacy": self.privacy, "Software": self.software}[page]()
            if page in ("Home", "Shortcuts"):
                self.cached[page] = self.content
            self.content.show_all()
        elif page == "Home":
            self.connection()
        self.stack.set_visible_child(self.content)
        if previous is not None and previous not in self.cached.values():
            previous.destroy()
        self.scroll.get_vadjustment().set_value(0)

    def shortcut(self, name, note, icon, fn, index):
        tile = style(Gtk.Button(), "shortcut")
        line = row(10 if self.compact else 15)
        tile.add(line)
        pack(line, glyph(icon, self.unit(21 if self.compact else 26)))
        copy = pack(line, column(3), True)
        copy.set_valign(Gtk.Align.CENTER)
        pack(copy, label(name, "block"))
        if self.compact:
            feedback.hint(tile, note)
        else:
            pack(copy, label(note, "fine"))
        pack(line, style(Gtk.Label(label=str(index), valign=Gtk.Align.CENTER), "keytag"))
        tile.get_accessible().set_name(f"{name}, {note}, shortcut {index}")
        tile.connect("clicked", lambda *_: fn())
        return tile

    def home(self):
        link = pack(self.content, style(Gtk.Button(), "network"))
        link.connect("clicked", lambda *_: self.go("Privacy"))
        link.get_accessible().set_name("Connection details and screen privacy")
        banner = row(0)
        link.add(banner)
        heading = pack(banner, column(self.unit(5)), True)
        margin = self.unit(12 if self.compact else 19)
        heading.set_margin_start(margin)
        heading.set_margin_top(margin)
        heading.set_margin_bottom(margin)
        self.flag = pack(heading, label("", "key", True))
        self.network = pack(heading, label("", "title", True))
        self.detail = pack(heading, label("", "fine", True))
        if self.custom and not self.slim and not self.prefs[1]:
            plate = desktop_print.illustration(self.custom, self.unit(208 if self.compact else 280))
            if plate:
                pack(banner, Gtk.Image.new_from_pixbuf(plate))
        elif not self.slim:
            action = pack(banner, row(8))
            action.set_margin_end(margin)
            action.set_valign(Gtk.Align.CENTER)
            pack(action, glyph("loom-privacy-symbolic", self.unit(22)))
            pack(action, label("Privacy", "block"))
            pack(action, label("F1", "keytag"))
        self.connection()
        self.garrett = pack(self.content, button("", lambda: self.run("/usr/local/bin/agent-garrett"),
                                                 "agent-garrett", "assistant"))
        size = self.unit(24 if self.compact else 31)
        self.garrett.glyph.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(
            self.palette.app_icon("agent-garrett"), size, size))
        line = self.garrett.get_child()
        pack(line, label("Agent Garrett", "caption"), self.compact)
        if not self.compact:
            pack(line, label("Chat, tasks and desktop control", "fine"), True)
        if not self.tiny:
            pack(line, label("Super+G", "keytag"))
        self.garrett.get_accessible().set_name("Open Agent Garrett, Super+G")
        pack(self.content, label("QUICK LAUNCH", "key"))
        options = [
            ("Web", "Internets and onion sites", "loom-web-symbolic", lambda: self.run("web")),
            (("Text editor", "Local notes", "loom-text-symbolic", lambda: self.run("mousepad")) if OFFLINE else
             ("Chat", "People and threads", "loom-chat-symbolic", lambda: self.run("chat"))),
            ("Games", "Arcade and puzzles", "loom-games-symbolic", lambda: self.run("games")),
            (("Wi-Fi", "Wi-Fi or Ethernet", "loom-wifi-symbolic", lambda: self.term("wifi")) if OFFLINE else
             ("Friends", "Private groups", "loom-friends-symbolic", lambda: self.run("friends"))),
            ("Files", "Home and downloads", "loom-files-symbolic", lambda: self.run("pcmanfm", str(HOME))),
            ("Tools", "Share and manage", "loom-tools-symbolic", lambda: self.run("tools"))]
        if self.custom:
            by_name = dict(zip(desktop_print.HOME, options))
            options = [by_name[name] for name in self.custom["home"]]
        self.shortcuts = [self.shortcut(*item, index=i) for i, item in enumerate(options, 1)]
        shortcuts = pack(self.content, Gtk.Grid(column_homogeneous=True, column_spacing=self.unit(16)))
        count = 1 if self.tiny else 2
        for i, item in enumerate(self.shortcuts):
            shortcuts.attach(item, i % count, i // count, 1, 1)
        grid(self.content, 2 if self.slim or self.prefs[0] or self.palette.pixels > 16 else 4, [button("Mail", lambda: self.run("mail"), "loom-mail-symbolic"),
                               button("Terminal", self.term, "loom-terminal-symbolic"),
                               button("Editor", lambda: self.run("geany"), "loom-editor-symbolic"),
                               button("New project", lambda: self.go("Studio"), "list-add-symbolic")])

        pack(self.content, label("WORKSPACES", "key"))
        desks = []
        for idx, (name, icon) in enumerate(zip(DESKS, ("loom-web-symbolic", "loom-studio-symbolic",
                                                       "loom-games-symbolic"))):
            item = button(name, lambda i=idx: self.switch_desk(i), icon, "desk")
            if not self.compact and not self.prefs[0] and self.palette.pixels <= 16:
                pack(item.get_child(), label(f"Super+F{idx+1}", "number"))
            item.get_accessible().set_name(f"Switch to {name}")
            desks.append(item)
        grid(self.content, 1 if self.tiny else 3, desks)

    def keyboard(self):
        pack(self.content, label("Super is the Windows or Command key. Use Tab to move between controls and Space to select.", "fine", True))
        sections = (
            ("Desktop", (("Toggle Start", "Super+Space"), ("Open Agent Garrett", "Super+G"), ("Open Web", "Super+B"),
                         ("Open Files", "Super+E"), ("Open Terminal", "Ctrl+Alt+T"),
                         ("Switch windows", "Alt+Tab"), ("Screen reader", "Super+Alt+S"),
                         ("Log out immediately", "Hold Super + F9 twice"))),
            ("Windows and workspaces", (
                ("Tile left or right", "Super+Left or Right"), ("Maximize or restore", "Super+Up"),
                ("Minimize", "Super+Down"), ("Close window", "Alt+F4"),
                *((name, f"Super+F{i}") for i, name in enumerate(DESKS, 1)), ("Window menu", "Alt+Space"))),
            ("In the launcher", (("Search apps    Ctrl+K", "Ctrl+K"), ("Quick launch in order", "1 – 6"),
                                 ("Open Agent Garrett", "Ctrl+G"), ("Open Web", "Ctrl+L"),
                                 ("Open Mail", "Ctrl+M"),
                                 ("Privacy", "F1"), ("Close Start", "Esc"))),
            ("Text and clipboard", (("Copy", "Ctrl+C"), ("Paste", "Ctrl+V"),
                                    ("Cut", "Ctrl+X"), ("Select all", "Ctrl+A"),
                                    ("Copy in Terminal", "Ctrl+Shift+C"), ("Paste in Terminal", "Ctrl+Shift+V"))),
            ("In Chat", (("Find people", "Ctrl+K"), ("Search discussions", "Ctrl+F"),
                         ("Public chat", "Alt+1"), ("Threads", "Alt+2"), ("Internets", "Alt+3"),
                         ("Back", "Esc"))),
            ("In Web", (("Address or search", "Ctrl+L"), ("Find on page", "Ctrl+F"),
                                ("New tab", "Ctrl+T"), ("Close tab", "Ctrl+W"),
                                ("Next tab", "Ctrl+Tab"), ("New window", "Ctrl+N"),
                                ("Reload", "Ctrl+R"), ("Stop loading", "Esc"),
                                ("Back or forward", "Alt+Left or Right"), ("Internets", "Alt+Home"),
                                ("Zoom in or out", "Ctrl+Plus or Minus"), ("Reset zoom", "Ctrl+0"),
                                ("Text mode", "Ctrl+Shift+R"), ("Images", "Ctrl+I"),
                                ("Connection details", "F6"), ("Page settings", "F10"))),
        )
        for section, items in sections:
            pack(self.content, label(section.upper(), "key"))
            cards = []
            for action, keys in items:
                line = style(row(8), "binding")
                pack(line, label(action, "caption", True), True)
                pack(line, style(Gtk.Label(label=keys), "keytag"))
                cards.append(line)
            grid(self.content, 1 if self.compact or self.prefs[0] else 2, cards)

    def switch_desk(self, index):
        self.minimize()
        self.run("wmctrl", "-s", str(index))

    def refresh(self, *_):
        self.index_apps()
        if self.page == "Software":
            self.go(self.page, True)

    def index_apps(self):
        # Read the desktop directory off the input thread, once per change.
        self.index_version += 1
        version = self.index_version

        def load():
            index = []
            for app in Gio.AppInfo.get_all():
                ident = app.get_id() or ""
                if not app.should_show() or ident in ("meshtor.desktop", "tint2.desktop", "openbox.desktop",
                                                       "meshtor-web.desktop", "xfce4-terminal.desktop",
                                                       "pcmanfm.desktop", "steam.desktop"):
                    continue
                title = LAUNCHER_NAMES.get(ident, app.get_display_name())
                index.append((title, app, ident.startswith("sgt-"),
                              f"{title} {app.get_display_name()} {app.get_executable()} {app.get_description() or ''}".casefold()))
            return sorted(index, key=lambda row: row[0].casefold())

        def ready(index):
            if version != self.index_version:
                return
            self.apps = index
            if self.pending_open is not None and self.pending_open == self.search.get_text():
                self.pending_open = None
                self.open_first()
            if self.page == "Applications" or self.search.get_text():
                self.go("Applications", True)
        self.later(load, ready)

    def filter(self, entry):
        self.pending_open = None
        if self.search_pending:
            GLib.source_remove(self.search_pending)
            self.search_pending = None
        if entry.get_text() or self.page == "Applications":
            def apply():
                self.search_pending = None
                if self.page != "Applications" or self.results.columns != (2 if self.compact else 3):
                    self.go("Applications", True)
                else:
                    items = self.matches()
                    if self.visible_results != self.result_key(items):
                        self.show_results(items)
                return False
            # Let GTK paint the keystroke first. Enter always uses the live text.
            self.search_pending = GLib.timeout_add(32, apply, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def open_first(self, *_):
        if self.search.get_text().strip():
            if self.apps is None:
                self.pending_open = self.search.get_text()
                return
            matches = self.matches()
            if matches:
                matches[0][1]()

    def launch_app(self, app):
        if (app.get_executable() in ("nvim", "htop")
                and app.get_filename() == "/usr/share/applications/" + app.get_executable() + ".desktop"):
            self.term(app.get_executable())
            return
        try:
            app.launch([], Gdk.Display.get_default().get_app_launch_context())
            self.minimize()
        except GLib.Error:
            self.message("Could not launch", "Check the application and its installed packages.")

    def matches(self):
        q = self.search.get_text().strip().casefold()
        items = []
        device_match = None
        for title, command, icon in [
            ("Web", ["web"], "loom-web-symbolic"),
            ("Terminal", terminal(palette=self.palette), "loom-terminal-symbolic"),
            ("Steam", terminal("/usr/local/bin/mesh-steam", palette=self.palette), "loom-games-symbolic"),
            ("Games", ["games"], "loom-games-symbolic"),
            ("Meridian Rush", ["python3", "-I", "-B", "/usr/local/lib/meshtor/flight_game.py", "rush"], "loom-rush-symbolic"),
            ("Vesper Patrol", ["python3", "-I", "-B", "/usr/local/lib/meshtor/flight_game.py", "patrol"], "loom-patrol-symbolic"),
            ("Luanti · Minetest", ["python3", "-I", "-B", "/usr/local/lib/meshtor/blocks.py"], "loom-games-symbolic"),
            ("Orbit catch", ORBIT, "loom-orbit-symbolic"),
            ("Rain benchmark", ["rain"], "loom-rain-symbolic"),
            ("Meridian 3D benchmark", ["rain", "--meridian"], "loom-meridian-symbolic"),
            ("Meridian Storm benchmark", ["rain", "--storm"], "loom-storm-symbolic"),
            ("Files", ["pcmanfm", str(HOME)], "loom-files-symbolic"),
            ("Tools", ["tools"], "loom-tools-symbolic"),
            *((("Chat", ["chat"], "loom-chat-symbolic"),
               ("Friends", ["friends"], "loom-friends-symbolic")) if not OFFLINE else ())]:
            if (q in title.casefold() or (title == "Web" and q in "internets")
                    or (title == "Files" and q in "pcmanfm file manager")):
                items.append((title, lambda c=command: self.run(*c), icon))
        if q:
            if not (SOURCE or DESTINATION) and q in ("config", "tfc", "tfc mode", "peer speed", "cover traffic"):
                device_match = ("Config · TFC mode", lambda: self.go("Settings", device="Config"),
                                "loom-privacy-symbolic")
            if q in "customize loom appearance typeface font text size colour color palette spacing theme scale":
                items.append(("Customize Loom", lambda: self.go("Settings", device="Loom"), "preferences-color-symbolic"))
            for title, icon, keywords in DEVICES:
                caption = title + " settings"
                if q in f"{title.casefold()} {keywords}" or q == caption.casefold():
                    entry = (caption, lambda t=title: self.go("Settings", device=t), icon)
                    if q in keywords.split() or q in (title.casefold(), caption.casefold(), "refresh rate"):
                        device_match = entry
                    else:
                        items.append(entry)
            for title, icon in NAV:
                if q in title.casefold() and title != "Applications":
                    items.append((title, lambda n=title: self.go(n), icon))
            for idx, name in enumerate(DESKS):
                if q in f"{name} workspace".casefold():
                    items.append((name + " workspace", lambda i=idx: self.switch_desk(i), "loom-apps-symbolic"))
        for name, app, puzzle, keywords in self.apps or ():
            if (q or not puzzle) and q in keywords:
                items.append((name, lambda a=app: self.launch_app(a), app_glyph(app)))
        items.sort(key=lambda item: not item[0].casefold().startswith(q))
        if device_match:
            items.insert(0, device_match)
        return items

    def result_key(self, items):
        return self.index_version, self.compact, tuple((title, icon) for title, _, icon in items)

    def applications(self):
        pack(self.content, label("Installed apps · Enter opens the first result", "fine", True))
        self.results = AppResults(self.content, 1 if self.tiny else 2 if self.compact else 3)
        self.show_results(self.matches())

    def show_results(self, items):
        if self.batch:
            GLib.source_remove(self.batch)
            self.batch = None
        self.visible_results = self.result_key(items)
        results = self.results
        results.reset(items, self.apps is None)
        self.scroll.get_vadjustment().set_value(0)
        start = 0

        def more():
            nonlocal start
            # Rebind every visible action in one turn. Only construction of
            # additional rows can be deferred between frames.
            limit = max(results.count, start + 2 * results.columns)
            for name, fn, icon in items[start:limit]:
                results.put(start, name, fn, icon)
                start += 1
            if start == len(items):
                self.batch = None
                return False
            return True

        if more():
            # At most one additional set of rows per display interval. A
            # continuous idle source can fill the frame queue during input.
            self.batch = GLib.timeout_add(16, more, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def studio(self):
        pack(self.content, label("Create a local project", "heading"))
        pack(self.content, label("Save in ~/Projects. Open the source in Geany and a terminal in the new folder.", wrap=True))
        form = pack(self.content, row())
        name = pack(form, Gtk.Entry(), True)
        name.set_placeholder_text("Project name")
        name.set_width_chars(10)
        name.set_max_length(40)
        name.get_accessible().set_name("Project name")
        choice = pack(form, Gtk.ComboBoxText())
        choice.get_accessible().set_name("Starter")
        for key, (title, _, _) in TEMPLATES.items():
            choice.append(key, title)
        choice.set_active(0)
        instruction = label("", "key", True)

        def hint(*_):
            command = TEMPLATES[choice.get_active_id()][2]
            instruction.set_text("RUN IN TERMINAL     " + command)

        def create(*_):
            title, kind = name.get_text(), choice.get_active_id()
            form.set_sensitive(False)
            instruction.set_text("Saving project…")

            def save():
                try:
                    return create_project(PROJECTS, title, kind)
                except (OSError, ValueError) as e:
                    return e

            def opened(result):
                if form.get_parent():
                    form.set_sensitive(True)
                    hint()
                if isinstance(result, FileExistsError):
                    self.message("Name already in use", "Choose a new project name. Existing files were left alone.")
                elif isinstance(result, ValueError):
                    self.message("Project name", str(result))
                elif isinstance(result, OSError):
                    self.message("Could not save", "Check the Projects folder and available disk space.")
                else:
                    self.run(*terminal(directory=result.parent, palette=self.palette))
                    self.run("geany", str(result))
                    if form.get_parent():
                        name.set_text("")
            self.later(save, opened)

        choice.connect("changed", hint)
        name.connect("activate", create)
        pack(form, button("Create", create, "list-add-symbolic", "primary"))
        pack(self.content, instruction)
        hint()
        pack(self.content, label("TOOLS", "key"))
        grid(self.content, 2, [
            button("Projects", self.open_projects, "loom-files-symbolic"),
            button("Python console", lambda: self.term("python3"), "loom-code-symbolic"),
            button("Neovim", lambda: self.term("nvim"), "loom-code-symbolic"),
            button("Agent Garrett", lambda: self.run("/usr/local/bin/agent-garrett"), "agent-garrett"),
            button("Editor", lambda: self.run("geany"), "loom-editor-symbolic"),
            button("Terminal", self.term, "loom-terminal-symbolic"),
            button("Play Orbit catch", lambda: self.run(*ORBIT), "loom-orbit-symbolic"),
            button("File integrity", lambda: self.go("Privacy"), "loom-privacy-symbolic")])
        pack(self.content, label("Python, Git, TinyCC, Make and virtual environments work offline. Choose Integrity lab to practice checking your own files for changes.", wrap=True))

    def open_projects(self):
        try:
            PROJECTS.mkdir(mode=0o700, exist_ok=True)
            self.run("pcmanfm", str(PROJECTS))
        except OSError:
            self.message("Projects unavailable", "Check your home directory.")

    def software(self):
        tip = ("Use your login password to install apps on this encrypted disk." if INSTALLED and OWNER else
               "Only an administrator can install system packages. Use Applications to browse installed software." if INSTALLED else
               "Use the password you set at boot. Live apps are lost at shutdown." if OWNER else
               "Restart and set a private password to install software. Browse included apps in Applications.")
        pack(self.content, label(tip, wrap=True))
        pack(self.content, label("Downloads use Debian’s signed catalog over Tor. Review space before approving. "
                                 "For Steam, use an encrypted disk and prepare games for Offline Mode.", "fine", True))
        controls = pack(self.content, row())
        pack(controls, button("Shared apps", lambda: self.term("apps", "--shared"), "folder-download-symbolic"))
        pack(controls, button("Debian packages", lambda: self.term("apps"), "loom-software-symbolic"))
        pack(controls, button("Refresh", lambda: self.go("Software"), "view-refresh-symbolic"))
        listing = pack(self.content, column(8))
        self.listing = listing

        def loaded(available):
            if self.page != "Software" or listing != self.listing:
                return
            items = []
            for key, (title, note, packages) in PACKS.items():
                b = style(Gtk.Button(), "tile")
                box = column(4)
                b.add(box)
                pack(box, label(title, "block"))
                pack(box, label(note, "fine", True))
                action = ("Open Steam" if key == "steam" and key in available else
                          "Installed" if key in available else "Review install" if OWNER else "Details")
                pack(box, label(action, "key"))
                b.get_accessible().set_name(f"{title}. {note}. {action}")
                if key == "steam" and key in available:
                    b.connect("clicked", lambda _: self.term("/usr/local/bin/mesh-steam"))
                elif key in available or not OWNER:
                    b.connect("clicked", lambda _, t=title, p=packages: self.message(t, "  ".join(p) + "\n\n" + tip))
                else:
                    b.connect("clicked", lambda _, k=key: self.term("apps", "--install", k))
                items.append(b)
            grid(listing, 1 if self.tiny else 2, items)
            listing.show_all()

        self.later(installed_packs, loaded)

    def speed_controls(self):
        page = self.content
        line = pack(page, row())
        pack(line, label("TFC mode", "heading"), True)
        toggle = pack(line, Gtk.Switch())
        toggle.set_valign(Gtk.Align.CENTER)
        toggle.get_accessible().set_name("TFC mode")
        toggle.set_sensitive(False)
        status = pack(page, label("Checking peer settings…", "block", True))
        pack(page, label("Standard sends on demand. Transfer timing is visible. TFC sends at a fixed pace, "
                         "even when idle. Each outgoing link uses about 22 MB/hour plus overhead and carries "
                         "up to 5.85 KiB/s at steady speed.", "fine", True))
        pack(page, label("Both modes encrypt peer links. For cover in both directions, both people must enable TFC. "
                         "Web traffic is separate. No mode guarantees anonymity.", "fine", True))
        actions = pack(page, row())
        state = {"busy": False, "enabled": None, "updating": False}

        def reflect(enabled):
            state["updating"] = True
            toggle.set_active(enabled)
            toggle.set_state(enabled)
            state["updating"] = False

        def control(command):
            if self.content is not page or state["busy"]:
                return
            state["busy"] = True
            toggle.set_sensitive(False)
            actions.set_sensitive(False)

            def request():
                try:
                    def ask(cmd):
                        with socket.socket(socket.AF_UNIX) as sock:
                            sock.settimeout(2)
                            sock.connect("/run/meshtor/control")
                            sock.sendall(cmd)
                            with sock.makefile("rb") as reply:
                                return tuple(map(int, reply.readline(64).split()))
                    if command in (b"FAST\n", b"SLOW\n"):
                        left, fast = ask(command)
                        command_mode = b"MODE\n"
                    else:
                        command_mode = command
                    enabled, left, fast, incoming, total = ask(command_mode)
                    if enabled in (0, 1) and 0 <= left <= 60 and 0 <= incoming <= total <= 16:
                        return bool(enabled), left, fast, incoming, total
                except (ValueError, OSError):
                    return None

            def ready(value):
                state["busy"] = False
                if self.content is not page:
                    return
                if value is None:
                    reflect(bool(state["enabled"]))
                    status.set_text("Peer settings unavailable. Retrying…")
                    if command != b"MODE\n":
                        self.message("TFC mode", "Could not confirm the change. Check the current mode before sending.")
                    return
                enabled, left, fast, incoming, total = value
                state["enabled"] = enabled
                reflect(enabled)
                toggle.set_sensitive(LINK_OWNER)
                actions.set_sensitive(enabled and LINK_OWNER)
                start.set_sensitive(not left)
                cancel.set_sensitive(bool(left))
                title = "TFC · Steady outgoing cover" if enabled else "Standard · On demand"
                if left:
                    title = f"TFC · Fast offer · {left}s left · {fast} fast links"
                status.set_text(title + (f"\n{incoming} of {total} links report incoming cover" if total else
                                         "\nNo peer reports yet"))

            self.later(request, ready)

        def switch_mode(_, enabled):
            if state["updating"]:
                return False
            previous = state["enabled"]
            if not LINK_OWNER or state["busy"] or previous is None or previous == enabled:
                return True
            state["busy"] = True
            reflect(previous)
            prompt = ("Enable TFC mode?", "All outgoing mesh links will send cover even when idle. "
                      "Allow about 45 MB/hour per link when both sides use steady cover, plus overhead. "
                      "Large transfers will take longer.") if enabled else (
                      "Return to Standard?", "Outgoing transfer timing will become visible. "
                      "This stops cover and cancels any fast offer. Peer links stay encrypted.")
            accepted = self.message(*prompt, True)
            state["busy"] = False
            if accepted:
                control(b"TFC1\n" if enabled else b"TFC0\n")
            return True

        toggle.connect("state-set", switch_mode)

        def confirm():
            if self.message("Offer faster transfers for one minute?",
                            "Each accepting peer link can use 60 MB plus network overhead, even when idle. "
                            "The speed change is visible. Steady cover resumes automatically.", True):
                control(b"FAST\n")

        start = pack(actions, button("Offer a fast minute", confirm))
        cancel = pack(actions, button("Return to steady", lambda: control(b"SLOW\n")))

        def refresh():
            if self.content is not page:
                return False
            control(b"MODE\n")
            return True

        refresh()
        GLib.timeout_add_seconds(2, refresh)

    def privacy(self):
        route = pack(self.content, style(column(7), "hero"))
        style(route, "route")
        self.route_state = pack(route, label("", "block", True))
        self.route_detail = pack(route, label("", "caption", True))
        self.discovery = pack(route, label("", "fine", True))
        self.connection()
        if not (SOURCE or DESTINATION):
            self.speed_controls()
        toggle = pack(self.content, Gtk.CheckButton(label="Screen privacy"))
        toggle.set_active(self.shield)
        pack(self.content, label("Hide taskbar titles, tooltips and Home connection details. "
                                 "Block the MeshTor VM clipboard in both directions. "
                                 "Open windows, app icons and this page stay visible.", "fine", True))

        def changed(item):
            try:
                appearance.save_shield(item.get_active())
            except OSError:
                with item.handler_block(handler):
                    item.set_active(self.shield)
                self.message("Screen privacy", "Could not save this setting.")
                return
            self.shield = item.get_active()
            self.connection()
        handler = toggle.connect("toggled", changed)

        def clear():
            for atom in (Gdk.SELECTION_CLIPBOARD, Gdk.SELECTION_PRIMARY):
                Gtk.Clipboard.get(atom).set_text("", 0)
            cleared.set_text("Replaced both selections. Other apps may keep copies.")
        pack(self.content, button("Clear clipboard and selected text", clear, "edit-clear-symbolic"))
        cleared = pack(self.content, label("Clears copied text and middle-click paste on this desktop.", "fine", True))
        pack(self.content, label("Verify a download", "heading"))
        pack(self.content, label("Compare with a trusted SHA-256 from the publisher. A match alone cannot establish who published it.", wrap=True))
        reference = pack(self.content, Gtk.Entry())
        reference.set_placeholder_text("Expected SHA-256 (optional)")
        reference.get_accessible().set_name("Expected SHA-256")
        result = Gtk.Entry(editable=False)
        result.set_placeholder_text("Calculated digest")
        result.get_accessible().set_name("Calculated digest")
        control = pack(self.content, row())
        state = label("")
        cancel = threading.Event()
        reference.connect("destroy", lambda _: cancel.set())

        def finish(outcome):
            if cancel.is_set() and self.page != "Privacy":
                return
            if not reference.get_parent():
                return
            choose.set_sensitive(True)
            stop.set_sensitive(False)
            reference.set_sensitive(True)
            result.set_text(outcome[0])
            state.set_text(outcome[1])

        def verify():
            expected = reference.get_text().strip().lower()
            if expected and not re.fullmatch("[0-9a-f]{64}", expected):
                state.set_text("Enter all 64 hexadecimal characters.")
                return
            chooser = Gtk.FileChooserDialog(title="Select a local file", transient_for=self.window, modal=True,
                                            icon=self.window.get_icon(),
                                            action=Gtk.FileChooserAction.OPEN)
            chooser.set_local_only(True)
            chooser.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Verify", Gtk.ResponseType.OK)
            filename = chooser.get_filename() if chooser.run() == Gtk.ResponseType.OK else None
            chooser.destroy()
            if not filename:
                return
            choose.set_sensitive(False)
            reference.set_sensitive(False)
            stop.set_sensitive(True)
            cancel.clear()
            state.set_text("Reading locally…")
            result.set_text("")

            def check():
                last = -1

                def progress(size, total):
                    nonlocal last
                    value = 100*size//max(total, 1)
                    if value != last and not cancel.is_set():
                        last = value
                        GLib.idle_add(state.set_text, f"Reading locally   {value}%")
                try:
                    computed = digest(filename, cancel, progress)
                    if not computed:
                        return "", "Cancelled"
                    if not expected:
                        return computed, "Calculated. No comparison."
                    return computed, "Match" if computed == expected else "Mismatch. Do not use this file."
                except (OSError, ValueError):
                    return "", "File unavailable or changed."
            self.later(check, finish)

        choose = pack(control, button("Choose file", verify, "document-open-symbolic", "primary"))
        stop = pack(control, button("Cancel", cancel.set))
        stop.set_sensitive(False)
        pack(control, state, True)
        pack(self.content, result)
        pack(self.content, label("CONNECTIONS", "key"))
        for text in (
                "Direct internet access is blocked. Web traffic uses this device’s Tor gateway even with zero peers. Local LAN mode reveals your LAN address to peers.",
                "Normal tabs allow scripts, images and third-party HTTPS. Use the Page menu to restrict them. Web has fewer fingerprinting defenses than Tor Browser. Signing in can identify you.",
                "Use Chat to find peers, follow public threads and discover listed Internets. Compare full addresses before sending a direct invitation. Use Private boot to disable global discovery.",
                "Live changes disappear at shutdown. On installed systems, lock the desktop when away. Boot files remain readable."):
            pack(self.content, label(text, "fine", True))

    def mark_theme(self):
        # Keep keyboard focus and scroll position when either picker changes.
        for key, item in self.content.themes.items():
            selected = key == self.theme and not self.custom
            ctx = item.get_style_context()
            ctx.remove_class("action" if selected else "primary")
            ctx.add_class("primary" if selected else "action")
            item.get_accessible().set_description("Current desktop theme" if selected else "Use this theme")
            item.glyph.set_from_icon_name("object-select-symbolic" if selected else "preferences-color-symbolic",
                                         Gtk.IconSize.BUTTON)

    def settings(self, device=None):
        if device == "Config" and not (SOURCE or DESTINATION):
            pack(self.content, button("Back to Settings", lambda: self.go("Settings"), "go-previous-symbolic"))
            pack(self.content, label("Config", "key"))
            self.speed_controls()
            pack(self.content, label("The owner sets this for everyone on this machine. Installed systems "
                                     "remember it. A fresh live boot starts in Standard. "
                                     "Both peers must offer a fast minute.", "fine", True))
            return
        if device == "Loom":
            import loom_ui
            self.content.themes = {}
            loom_ui.editor(self)
            return
        if device:
            from devices_ui import DevicePanel
            self.content.themes = {}
            DevicePanel(self, device)
            return
        import stacks
        if not (SOURCE or DESTINATION):
            pack(self.content, button("Config · TFC mode", lambda: self.go("Settings", device="Config"),
                                      "loom-privacy-symbolic"))
        library = stacks.menu()
        if library["items"]:
            line = pack(self.content, row())
            pack(line, label("Design stack", "heading"))
            picker = pack(line, Gtk.ComboBoxText(), True)
            picker.get_accessible().set_name("Design stack")
            picker.append("personal", "My settings")
            for item in library["items"]:
                suffix = " · built in" if item["installed"] else " · downloaded"
                picker.append(item["id"], item["name"] + suffix + " · " + item["id"][:8])
            picker.set_active_id(library["active"] or "personal")

            def choose(widget):
                key = widget.get_active_id()
                try:
                    stacks.select("" if key == "personal" else key)
                    self.apply(self.theme)
                except (ValueError, OSError):
                    self.message("Appearance", "That design is unavailable. Reopen Settings.")
            picker.connect("changed", choose)
            pack(self.content, label("Reopen apps for new prints. My settings restores your own designs.", "muted", True))
        pack(self.content, label("Desktop theme", "heading"))

        def theme(name):
            if self.theme == name and not self.custom:
                return
            try:
                if self.custom:
                    desktop_print.save(None)
                appearance.write(name)
                self.apply(name)
            except OSError:
                self.message("Appearance", "Could not save the desktop theme.")
        self.content.themes = {
            key: button(title, lambda n=key: theme(n), "preferences-color-symbolic")
            for key, title in appearance.CHOICES.items()}
        self.mark_theme()
        grid(self.content, 1 if self.tiny else 3, self.content.themes.values())
        pack(self.content, button("Customize Loom", lambda: self.go("Settings", device="Loom"),
                                  "preferences-color-symbolic"))
        pack(self.content, label("Adjust colors, type, size and spacing. Web → Studio has prints and pinned apps.",
                                 "fine", True))
        pack(self.content, label("DEVICES", "key"))
        grid(self.content, 3, [button(title, lambda t=title: self.go("Settings", device=t), icon)
                               for title, icon, _ in DEVICES])
        def background():
            import backgrounds
            backgrounds.select(self)
        pack(self.content, button("Desktop background", background, "image-x-generic-symbolic"))
        if INSTALLED:
            pack(self.content, label("LOCAL LOGIN", "key"))
            grid(self.content, 2, [
                button("Accounts", lambda: self.term("/usr/local/bin/accounts"), "loom-friends-symbolic"),
                button("Sign out", self.logout, "system-log-out-symbolic")])
        pack(self.content, label("ACCESSIBILITY", "key"))
        controls = pack(self.content, column(3) if self.slim else row())

        def changed(widget, index):
            prefs = list(self.prefs)
            prefs[index] = widget.get_active()
            try:
                appearance.save_access(*prefs)
            except OSError:
                self.message("Accessibility", "Could not save your preference.")
                return
            self.prefs = tuple(prefs)
            self.apply(self.theme)

        for i, title in enumerate(("Larger launcher text", "High contrast launcher")):
            check = pack(controls, Gtk.CheckButton(label=title), True)
            check.set_active(self.prefs[i])
            check.connect("toggled", changed, i)
        grid(self.content, 2, [
            button("Screen reader", lambda: self.run("mesh-speech"), "audio-volume-high-symbolic"),
            button("Keyboard shortcuts", lambda: self.go("Shortcuts"), "loom-keys-symbolic")])
        pack(self.content, label("SYSTEM", "key"))
        grid(self.content, 2, [
            button("Wi-Fi", lambda: self.term("wifi"), "loom-wifi-symbolic"),
            button("Controller", lambda: self.run("jstest-gtk"), "loom-games-symbolic"),
            button("Rain benchmark", lambda: self.run("rain"), "loom-rain-symbolic"),
            button("System monitor", lambda: self.term("htop"), "loom-load-symbolic"),
            button("Meridian 3D benchmark", lambda: self.run("rain", "--meridian"), "loom-meridian-symbolic"),
            button("Meridian Storm benchmark", lambda: self.run("rain", "--storm"), "loom-storm-symbolic")])


def main(session_renderer=None):
    GLib.set_prgname("MeshHome")
    GLib.set_application_name("Home")
    Gdk.set_program_class("MeshHome")
    desktop = Desktop(session_renderer)
    from app_windows import AppWindows
    desktop.app_windows = AppWindows(desktop.palette)
    desktop.start_socket = start_panel.listen(GLib, desktop.toggle, desktop.logout)
    desktop.logout_key = start_panel.bind_logout(GLib, desktop.end_session)
    try:
        Gtk.main()
    finally:
        desktop.app_windows.close()
