"""MeshTor workspace. Native GTK controls, one drawing area for decoration."""
import math
from pathlib import Path
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

import accounts
import appearance
from layout import DESKS
from workbench import PACKS, TEMPLATES, Indicator, create_project, digest, installed_packs

HOME = Path.home()
PROJECTS = HOME / "Projects"
INSTALLED = Path("/etc/meshtor-installed").is_file()
BOOT = Path("/proc/cmdline").read_text().split()
OFFLINE = "meshtor.offline" in BOOT
PRIVATE = "meshtor.private" in BOOT
OWNER = accounts.administrator() if INSTALLED else "meshtor.owner" in BOOT
ORBIT = ["/usr/bin/python3", "-I", "/usr/local/lib/meshtor/orbit.py"]
NAV = (("Home", "go-home-symbolic"), ("Applications", "view-grid-symbolic"),
       ("Studio", "applications-engineering-symbolic"), ("Software", "system-software-install-symbolic"),
       ("Privacy", "security-high-symbolic"), ("Shortcuts", "input-keyboard-symbolic"),
       ("Settings", "preferences-system-symbolic"))
DEVICES = (("Display", "video-display-symbolic", "resolution screen refresh rate monitor"),
           ("Graphics", "applications-graphics-symbolic", "gpu acceleration rendering buffering"),
           ("Sound", "audio-volume-high-symbolic", "volume mute audio speakers microphone"))


def row(space=9):
    return Gtk.Box(spacing=space)


def column(space=9):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space)


def pack(box, child, fill=False):
    box.pack_start(child, fill, fill, 0)
    return child


def style(widget, name):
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
        name = "go-next-symbolic"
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
        if cell.get_tooltip_text() != title:
            cell.set_tooltip_text(title)
            cell.get_accessible().set_name(title)
        cell.action = action
        cell.show()
        self.count = i + 1


def mesh(area, cr, accent, garrett=False):
    """Rasterize once per widget size and colour, even while typing."""
    import cairo
    w, h = area.get_allocated_width(), area.get_allocated_height()
    if w < 1 or h < 1:
        return
    if w*h > 2_000_000:
        draw_mesh(cr, accent, w, h, garrett)
        return
    key = (w, h, accent, garrett)
    if getattr(area, "_mesh_key", None) != key:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        draw_mesh(cairo.Context(surface), accent, w, h, garrett)
        area._mesh_pixels, area._mesh_key = surface, key
    cr.set_source_surface(area._mesh_pixels, 0, 0)
    cr.paint()


def draw_mesh(cr, accent, w, h, garrett):
    color = Gdk.RGBA()
    color.parse(accent)
    def ink(alpha):
        cr.set_source_rgba(color.red, color.green, color.blue, alpha * (.68 if garrett else 1))
    cr.set_line_width(1)
    for x in range(0, w, 16):
        for y in range(10, h, 16):
            cr.rectangle(x, y, 1, 1)
    ink(.22)
    cr.fill()
    # perspective grid folded around two peaks
    def point(i, j):
        x = i / 32
        y = j / 17
        rise = (.58 * math.exp(-((x - .57 + y*.18) ** 2 * 54 + (y-.42)**2*10))
                + .30 * math.exp(-((x - .83) ** 2 * 64 + (y-.72)**2*9)))
        return w * (x + y*(x-.52)*.36), h * (.41 + y*.53 - rise + .045*math.cos(14*x+4*y))
    for j in range(17):
        for i in range(32):
            cr.move_to(*point(i, j))
            for p in ((i+1, j), (i+1, j+1), (i, j+1)):
                cr.line_to(*point(*p))
            cr.close_path()
            cr.set_source_rgba(.05, .05, .05, .74)
            cr.fill_preserve()
            ink(min(1, i/9) * (.35 + .43*math.exp(-((i-16)**2/40 + (j-8)**2/26))))
            cr.stroke()
    for p in ((15, 7), (26, 12), (6, 15)):
        x, y = point(*p)
        for radius, alpha in ((10, .14), (4, .4), (2.5, 1)):
            ink(alpha)
            cr.arc(x, y, radius, 0, 2*math.pi)
            cr.fill()
    if garrett:
        # Reuse the outlined silhouette already bundled for the taskbar.
        icons = Gtk.IconTheme.get_default()
        if icons.has_icon("agent-garrett"):
            size = min(w, h, 256)
            mark = icons.load_icon("agent-garrett", size, Gtk.IconLookupFlags.FORCE_SIZE)
            mono = mark.copy()
            mark.saturate_and_pixelate(mono, 0, False)
            Gdk.cairo_set_source_pixbuf(cr, mono, round((w - size) * .80), h - size + 5)
            cr.paint()
    return False


class Desktop:
    def __init__(self, session_renderer=None):
        self.window = Gtk.Window(title="MeshTor")
        self.window.set_role("MeshHome")
        self.window.stick()
        self.window.set_decorated(False)
        screen = self.window.get_screen()
        self.width = min(1030, screen.get_width()-18)
        self.height = min(697, screen.get_height()-60)
        self.compact = self.width < 900 or self.height < 600
        self.window.set_default_size(self.width, self.height)
        self.window.set_position(Gtk.WindowPosition.CENTER)
        self.window.connect("delete-event", self.minimize)
        self.window.connect("key-press-event", self.keys)
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.device_reads = {}
        self.session_renderer = session_renderer
        self.renderer_info = None
        self.source = Indicator()
        self.info = {}
        self.indicator_pending = False
        self.theme = None
        self.page = ""
        self.prefs = appearance.access()
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(screen, self.css, 700)
        self.apply(appearance.read())
        frame = row(0)
        self.window.add(frame)
        self.rail = rail = pack(frame, style(column(3), "rail"))
        rail.set_size_request(149 if self.compact else 182, -1)
        brand = pack(rail, style(row(8), "brand"))
        self.logo = pack(brand, Gtk.Image())
        self.icon()
        pack(brand, label("MESHTOR", "brandname"), True)
        self.nav = {}
        for name, icon in NAV:
            self.nav[name] = pack(rail, button(name, lambda n=name: self.go(n), icon, "nav"))
        pack(rail, column(), True)
        pack(rail, button("Garrett", lambda: self.run("/usr/local/bin/agent-garrett"), "agent-garrett", "nav"))
        pack(rail, button("Wi-Fi", lambda: self.term("wifi"), "network-wireless-symbolic", "nav"))
        if INSTALLED:
            pack(rail, button("Lock", lambda: self.run("xset", "s", "activate"), "system-lock-screen-symbolic", "nav"))
        pack(rail, button("Shut down", self.power, "system-shutdown-symbolic", "nav"))
        main = pack(frame, column(0), True)
        bar = pack(main, style(row(12), "top"))
        self.location = pack(bar, label("Home", "heading"))
        self.location.set_size_request(102 if self.compact else 150, -1)
        self.search = pack(bar, Gtk.SearchEntry(), True)
        self.search.set_width_chars(13)
        self.search.set_placeholder_text("Search apps")
        self.search.get_accessible().set_name("Search applications")
        self.search.connect("changed", self.filter)
        self.search_pending = self.batch = None
        self.index_version = 0
        self.pending_open = None
        self.search.connect("activate", self.open_first)
        self.search.connect("stop-search", lambda *_: self.go("Home"))
        minimize = pack(bar, button("", self.minimize, "window-minimize-symbolic", "nav"))
        minimize.set_tooltip_text("Minimize")
        minimize.get_accessible().set_name("Minimize")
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
        pack(self.status, label("ENCRYPTED DISK   ·   UNLOCKED" if INSTALLED else
                                "OWNER   ·   LIVE" if OWNER else "LIVE SESSION", "key"), True)
        self.indicator = pack(self.status, label("Starting", "muted"))
        self.apps = None
        self.monitor = Gio.AppInfoMonitor.get()
        self.monitor.connect("changed", self.refresh)
        self.index_apps()
        self.go("Home")
        screen.connect("size-changed", self.resolution)
        self.window.show_all()
        self.shortcuts[0].grab_focus()
        self.poll()
        GLib.timeout_add(1100, self.poll)

    def resolution(self, screen):
        # Keep in-progress forms, verification jobs and selections intact.
        self.width = min(1030, screen.get_width() - 18)
        self.height = min(697, screen.get_height() - 60)
        self.compact = self.width < 900 or self.height < 600
        self.rail.set_size_request(149 if self.compact else 182, -1)
        self.location.set_size_request(102 if self.compact else 150, -1)
        self.stack.set_margin_start(16 if self.compact else 24)
        self.stack.set_margin_end(16 if self.compact else 24)
        self.apply(self.theme)
        if self.page in ("Home", "Shortcuts"):
            self.go(self.page)
        self.window.resize(self.width, self.height)
        self.window.move((screen.get_width()-self.width)//2,
                         max(0, (screen.get_height()-self.height)//2 - 15))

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
        palette = appearance.THEMES[name]
        bg, panel, raised, edge = palette.bg, palette.panel, palette.raised, palette.edge
        accent, fg, soft = palette.accent, palette.text, palette.muted
        if contrast:
            bg, panel, raised, edge = "#000000", "#080808", "#151515", "#f6f6f6"
            accent, fg, soft = "#ffe151", "#ffffff", "#ffffff"
        self.accent = accent
        size = (15 if self.compact else 17) if large else (12 if self.compact else 14)
        pad = 7 if self.compact else 11
        font = palette.heading
        if hasattr(self, "rail"):
            self.rail.set_size_request((170 if self.compact else 210) if large else
                                       (149 if self.compact else 182), -1)
        self.css.load_from_data(f"""
        button, entry {{transition:none;}}
        window, viewport {{background:{bg};color:{fg};}}
        * {{font: {size}px 'DejaVu Sans'; text-shadow:none;}}
        .rail {{background:{panel}; padding:{pad}px; border-right:1px solid {edge};}}
        .brand {{padding:10px 3px 19px;}}
        .brandname {{font:bold {14 if self.compact else 17}px '{font}'; color:{fg};letter-spacing:1px;}}
        .top {{padding:{pad+5}px {pad*2}px;}}
        entry {{background:{panel};color:{fg};border:1px solid {edge};border-radius:7px;min-height:32px;}}
        entry:focus {{border-color:{accent};box-shadow:none;}}
        entry selection, checkbutton check:checked {{background:{accent};color:{bg};border-color:{accent};}}
        checkbutton {{color:{fg};}}
        .footer {{padding:10px 22px;border-top:1px solid {edge};}}
        button {{background:{panel};color:{fg};border:1px solid {edge};padding:{pad}px;
                 border-radius:7px; box-shadow:none; transition:none;}}
        button.nav {{border-color:transparent; background:transparent;color:{soft};
                     padding:{max(3, min(pad, (self.height - 400) // 24))}px {pad}px;}}
        .binding {{padding:6px 11px; background:{panel};border-radius:6px;}}
        .keycap {{font:bold {max(11, size-1)}px 'DejaVu Sans';color:{fg};
                  background:{raised};border:1px solid {edge};border-bottom-width:2px;
                  padding:3px 7px;border-radius:5px;}}
        button.nav.active {{color:{accent};background:{raised};border-color:{edge};}}
        button.nav.active label {{font-weight:bold;}}
        button.action image, .key, button.tile image {{color:{accent};}}
        .muted {{color:{soft};}}
        button:hover {{color:{fg}; background:{raised};border-color:{accent};}}
        button:active {{background:{edge};}}
        button:focus, checkbutton:focus {{outline:2px solid {accent};outline-offset:-3px;}}
        .hero {{background:{panel};border:1px solid {edge}; border-radius:10px;}}
        .heading {{font:bold {size+6}px '{font}';color:{fg};}}
        .title {{font:bold {size+(10 if self.compact else 18)}px '{font}';color:{fg};}}
        .key {{font:bold {max(11,size-2)}px 'DejaVu Sans';letter-spacing:1px;}}
        .block {{font:bold {size+1}px 'DejaVu Sans';color:{fg};}}
        .fine {{font:{max(11,size-1)}px 'DejaVu Sans';color:{soft};}}
        button.primary {{background:{accent};border-color:{accent};color:{bg};}}
        button.primary:focus {{outline-color:#101010;}}
        button.primary:hover {{background:{soft if accent == fg else fg};}}
        button.primary label {{font-weight:bold;}}
        button.tile {{padding:{pad+2}px;}}
        button.desk {{padding:7px {pad}px; background:{panel}; border-radius:6px;}}
        button.desk:hover {{background:{raised};border-color:{accent};}}
        button.desk image {{color:{accent};}}
        .devices .hero {{padding:{pad+4}px;}}
        .devices treeview.view {{background:{bg};color:{fg};}}
        .devices treeview.view:hover {{background:{raised};}}
        .devices treeview.view:selected {{background:{accent};color:{bg};}}
        .devices button:disabled, .devices switch:disabled {{opacity:0.55;}}
        .devices switch:checked, .devices scale highlight {{background:{accent};color:{bg};}}
        .devices switch slider {{background:{fg};}}
        .devices switch:checked slider {{background:{panel};}}
        .devices scale {{padding:10px;}}
        .devices scale trough, .devices scale highlight {{min-height:6px;border:0;border-radius:6px;padding:0;}}
        .devices scale trough {{background:{edge};}}
        .devices scale slider {{background:{fg};border:1px solid {bg};min-width:18px;min-height:18px;margin:-7px;}}
        .devices switch:focus, .devices scale:focus {{outline:2px solid {accent};}}
        """.encode())
        if hasattr(self, "logo"):
            self.icon()
            self.window.queue_draw()
        if self.page == "Settings":
            self.mark_theme()

    def icon(self):
        path = appearance.THEMES[self.theme].icon
        self.window.set_icon_from_file(path)
        size = 26 if self.compact else 32
        self.logo.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(path, size, size))

    def later(self, job, ready):
        def done(result):
            if not result.cancelled():
                GLib.idle_add(ready, result.result())
        self.pool.submit(job).add_done_callback(done)

    def poll(self):
        name = appearance.read()
        if name != self.theme:
            self.apply(name)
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
        if OFFLINE:
            flag, note = "LAN ONLY", "Nearby peers can see your local IP."
        elif not ready:
            flag, note = "CONNECTING", "Waiting for Tor. Direct access is blocked."
        elif not web:
            flag, note = "WEB OFF", "This Internet allows peer traffic only."
        else:
            flag = "TOR READY"
            note = "Web access is ready." if n else "Browse now while peers connect."
        def update_label(widget, value):
            if widget.get_text() != value:
                widget.set_text(value)

        update_label(self.indicator, f"{peers}    ·    {flag}")
        if self.page == "Home":
            update_label(self.network, title)
            update_label(self.detail, note)
            update_label(self.flag, flag + ("   ·   " if self.compact else "     ·     ") + peers.upper())

    def message(self, title, text, confirm=False):
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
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
        if self.message("Sign out?", "Save your work first. All apps will close. The disk stays unlocked.", True):
            self.run("loginctl", "terminate-session", "self")

    def minimize(self, *_):
        self.window.iconify()
        return True

    def run(self, *args):
        try:
            subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.message("Unable to open", "Check that this program is installed.")

    def term(self, *cmd):
        self.run("xfce4-terminal", "--disable-server", *(["--execute", *cmd] if cmd else []))

    def keys(self, _, event):
        name = Gdk.keyval_name(event.keyval)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if name == "l":
                self.run("/usr/local/bin/web", "--focus-address")
            elif name == "g":
                self.run("/usr/local/bin/agent-garrett")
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
            self.go("Home")
            self.shortcuts[0].grab_focus()
        elif self.page == "Home" and not self.search.is_focus() and name in tuple("123456"):
            self.shortcuts[int(name)-1].clicked()
        elif name == "F1":
            self.go("Privacy")
        else:
            return False
        return True

    def go(self, page, searching=False, device=None):
        if self.batch:
            GLib.source_remove(self.batch)
            self.batch = None
        self.results = None
        if self.page != page:
            if self.page in self.nav:
                self.nav[self.page].get_style_context().remove_class("active")
            self.page = page
            self.location.set_text(page)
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
            self.content = column(12)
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

    def tile(self, name, note, icon, fn, index=0):
        tile = style(Gtk.Button(), "tile")
        box = column(5)
        tile.add(box)
        top = pack(box, row(6))
        pack(top, glyph(icon, 21 if self.compact else 24))
        pack(box, label(name, "block"))
        if not self.compact:
            pack(box, label(note, "fine"))
        if self.compact:
            tile.set_tooltip_text(note)
        tile.get_accessible().set_name(f"{name}, {note}, shortcut {index}")
        tile.connect("clicked", lambda *_: fn())
        return tile

    def home(self):
        banner = pack(self.content, style(row(0), "hero"))
        heading = pack(banner, column(5), True)
        heading.set_margin_start(14 if self.compact else 22)
        heading.set_margin_top(13 if self.compact else 21)
        heading.set_margin_bottom(heading.get_margin_top())
        self.flag = pack(heading, label("", "key"))
        self.network = pack(heading, label("", "title"))
        self.detail = pack(heading, label("", "fine", True))
        scene = Gtk.DrawingArea()
        scene.set_size_request(int(self.width * (.235 if self.compact else .30)), 100 if self.compact else 142)
        scene.connect("draw", lambda area, cr: mesh(area, cr, self.accent, self.theme == "Agent Garrett"))
        pack(banner, scene)
        self.connection()
        pack(self.content, label("QUICK LAUNCH", "key"))
        options = [
            ("Internets", "Web and onion sites", "web-browser-symbolic", lambda: self.run("web")),
            (("Notes", "Local text editor", "document-edit-symbolic", lambda: self.run("mousepad")) if OFFLINE else
             ("Chat", "People and threads", "mail-message-new-symbolic", lambda: self.run("chat"))),
            ("Games", "Arcade and puzzles", "applications-games-symbolic", lambda: self.run("games")),
            (("Network", "Wi-Fi or Ethernet", "network-wired-symbolic", lambda: self.term("wifi")) if OFFLINE else
             ("Friends", "Private groups", "system-users-symbolic", lambda: self.run("friends"))),
            ("Files", "Home and downloads", "folder-symbolic", lambda: self.run("pcmanfm", str(HOME))),
            ("Tools", "Share and manage", "applications-utilities-symbolic", lambda: self.run("tools"))]
        self.shortcuts = [self.tile(*item, index=i) for i, item in enumerate(options, 1)]
        grid(self.content, 3, self.shortcuts)
        grid(self.content, 3, [button("Terminal", self.term, "utilities-terminal-symbolic"),
                               button("Editor", lambda: self.run("geany"), "document-edit-symbolic"),
                               button("New project", lambda: self.go("Studio"), "list-add-symbolic", "primary")])

        pack(self.content, label("WORKSPACES", "key"))
        desks = []
        for idx, (name, icon) in enumerate(zip(DESKS, ("web-browser-symbolic", "applications-engineering-symbolic",
                                                       "applications-games-symbolic"))):
            item = button(name, lambda i=idx: self.switch_desk(i), icon, "desk")
            item.set_tooltip_text(f"Switch to {name}")
            item.get_accessible().set_name(item.get_tooltip_text())
            desks.append(item)
        grid(self.content, 3, desks)

    def keyboard(self):
        pack(self.content, label("Super is the Windows or Command key. Use Tab to move between controls and Space to select.", "fine", True))
        sections = (
            ("Desktop", (("Show Home", "Super+Space"), ("Open Web", "Super+B"),
                         ("Open Files", "Super+E"), ("Open Terminal", "Ctrl+Alt+T"),
                         ("Switch windows", "Alt+Tab"), ("Screen reader", "Super+Alt+S"))),
            ("Windows and workspaces", (
                ("Tile left or right", "Super+← or →"), ("Maximize or restore", "Super+↑"),
                ("Minimize", "Super+↓"), ("Close window", "Alt+F4"),
                *((name, f"Super+F{i}") for i, name in enumerate(DESKS, 1)), ("Window menu", "Alt+Space"))),
            ("In the launcher", (("Search apps", "Ctrl+K"), ("Quick launch in order", "1 – 6"),
                                 ("Open Agent Garrett", "Ctrl+G"), ("Open Web", "Ctrl+L"),
                                 ("Privacy", "F1"), ("Return to Home", "Esc"))),
            ("Text and clipboard", (("Copy", "Ctrl+C"), ("Paste", "Ctrl+V"),
                                    ("Cut", "Ctrl+X"), ("Select all", "Ctrl+A"),
                                    ("Copy in Terminal", "Ctrl+Shift+C"), ("Paste in Terminal", "Ctrl+Shift+V"))),
            ("In Chat", (("Find people", "Ctrl+K"), ("Search discussions", "Ctrl+F"),
                         ("Public chat", "Alt+1"), ("Threads", "Alt+2"), ("Internets", "Alt+3"),
                         ("Back", "Esc"))),
            ("In MeshTor Web", (("Address or search", "Ctrl+L"), ("Find on page", "Ctrl+F"),
                                ("New tab", "Ctrl+T"), ("Close tab", "Ctrl+W"),
                                ("Next tab", "Ctrl+Tab"), ("New window", "Ctrl+N"),
                                ("Reload", "Ctrl+R"), ("Stop loading", "Esc"),
                                ("Back or forward", "Alt+← or →"), ("Internets", "Alt+Home"),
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
                pack(line, style(Gtk.Label(label=keys), "keycap"))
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
                                                       "meshtor-web.desktop", "xfce4-terminal.desktop"):
                    continue
                title = app.get_display_name()
                index.append((title, app, ident.startswith("sgt-"),
                              f"{title} {app.get_executable()} {app.get_description() or ''}".casefold()))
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
        try:
            app.launch([], Gdk.Display.get_default().get_app_launch_context())
        except GLib.Error:
            self.message("Could not launch", "Check the application and its installed packages.")

    def matches(self):
        q = self.search.get_text().strip().casefold()
        items = []
        device_match = None
        for title, command, icon in [
            ("MeshTor Web", ["web"], "web-browser-symbolic"),
            ("Terminal", ["xfce4-terminal"], "utilities-terminal-symbolic"),
            ("Games", ["games"], "applications-games-symbolic"),
            ("Orbit catch", ORBIT, "media-playback-start-symbolic"),
            ("Rain benchmark", ["rain"], "utilities-system-monitor-symbolic"),
            ("Files", ["pcmanfm", str(HOME)], "folder-symbolic"),
            ("Tools", ["tools"], "applications-utilities-symbolic"),
            *((("Chat", ["chat"], "mail-message-new-symbolic"),
               ("Friends", ["friends"], "system-users-symbolic")) if not OFFLINE else ())]:
            if q in title.casefold():
                items.append((title, lambda c=command: self.run(*c), icon))
        if q:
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
                    items.append((name + " workspace", lambda i=idx: self.switch_desk(i), "view-grid-symbolic"))
        for name, app, puzzle, keywords in self.apps or ():
            if (q or not puzzle) and q in keywords:
                items.append((name, lambda a=app: self.launch_app(a), None))
        items.sort(key=lambda item: not item[0].casefold().startswith(q))
        if device_match:
            items.insert(0, device_match)
        return items

    def result_key(self, items):
        return self.index_version, self.compact, tuple((title, icon) for title, _, icon in items)

    def applications(self):
        pack(self.content, label("Installed apps     ·     Enter opens the first result", "fine", True))
        self.results = AppResults(self.content, 2 if self.compact else 3)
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
                    self.run("xfce4-terminal", "--working-directory=" + str(result.parent))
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
            button("Projects", self.open_projects, "folder-symbolic"),
            button("Python console", lambda: self.term("python3"), "utilities-terminal-symbolic"),
            button("Neovim", lambda: self.term("nvim"), "accessories-text-editor-symbolic"),
            button("Agent Garrett", lambda: self.run("/usr/local/bin/agent-garrett"), "agent-garrett"),
            button("Geany", lambda: self.run("geany"), "document-edit-symbolic"),
            button("Terminal", self.term, "utilities-terminal-symbolic"),
            button("Play Orbit catch", lambda: self.run(*ORBIT), "media-playback-start-symbolic"),
            button("File integrity", lambda: self.go("Privacy"), "security-high-symbolic")])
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
               "Use the temporary root password. Live apps are lost at shutdown." if OWNER else
               "To install packages, boot an Owner session or use an encrypted installation. Browse included apps in Applications.")
        pack(self.content, label(tip, wrap=True))
        pack(self.content, label("Downloads use Debian’s signed catalog over Tor. Review dependencies and space before approving. External app connections can still be blocked.", "fine", True))
        controls = pack(self.content, row())
        pack(controls, button("Shared apps", lambda: self.term("apps", "--shared"), "folder-download-symbolic"))
        pack(controls, button("Debian packages", lambda: self.term("apps"), "system-software-install-symbolic"))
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
                action = "Installed" if key in available else "Review install" if OWNER else "Details"
                pack(box, label(action, "key"))
                b.get_accessible().set_name(f"{title}. {note}. {action}")
                if key in available or not OWNER:
                    b.connect("clicked", lambda _, t=title, p=packages: self.message(t, "  ".join(p) + "\n\n" + tip))
                else:
                    b.connect("clicked", lambda _, k=key: self.term("apps", "--install", k))
                items.append(b)
            grid(listing, 2, items)
            listing.show_all()

        self.later(installed_packs, loaded)

    def privacy(self):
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
            chooser = Gtk.FileChooserDialog(title="Select a local file", transient_for=self.window,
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
                "Normal tabs allow scripts, images and third-party HTTPS. Use the Page menu to restrict them. MeshTor Web has fewer fingerprinting defenses than Tor Browser. Signing in can identify you.",
                "Use Chat to find peers, follow public threads and discover listed Internets. Compare full addresses before sending a direct invitation. Use Private boot to disable global discovery.",
                "Live changes disappear at shutdown. On installed systems, lock the desktop when away. Boot files remain readable."):
            pack(self.content, label(text, "fine", True))

    def mark_theme(self):
        # Keep keyboard focus and scroll position when either picker changes.
        for key, item in self.content.themes.items():
            selected = key == self.theme
            ctx = item.get_style_context()
            ctx.remove_class("action" if selected else "primary")
            ctx.add_class("primary" if selected else "action")
            item.get_accessible().set_description("Current desktop theme" if selected else "Use this theme")
            item.glyph.set_from_icon_name("object-select-symbolic" if selected else "preferences-color-symbolic",
                                         Gtk.IconSize.BUTTON)

    def settings(self, device=None):
        if device:
            from devices_ui import DevicePanel
            self.content.themes = {}
            DevicePanel(self, device)
            return
        pack(self.content, label("Desktop theme", "heading"))

        def theme(name):
            if self.theme == name:
                return
            try:
                appearance.write(name)
                self.apply(name)
            except OSError:
                self.message("Appearance", "Could not save the desktop theme.")
        self.content.themes = {
            key: button(title, lambda n=key: theme(n), "preferences-color-symbolic")
            for key, title in appearance.CHOICES.items()}
        self.mark_theme()
        grid(self.content, 3, self.content.themes.values())
        pack(self.content, label("DEVICES", "key"))
        grid(self.content, 3, [button(title, lambda t=title: self.go("Settings", device=t), icon)
                               for title, icon, _ in DEVICES])
        if INSTALLED:
            pack(self.content, label("LOCAL LOGIN", "key"))
            grid(self.content, 2, [
                button("Accounts", lambda: self.term("/usr/local/bin/accounts"), "system-users-symbolic"),
                button("Sign out", self.logout, "system-log-out-symbolic")])
        pack(self.content, label("ACCESSIBILITY", "key"))
        controls = pack(self.content, row())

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
            button("Keyboard shortcuts", lambda: self.go("Shortcuts"), "input-keyboard-symbolic")])
        pack(self.content, label("SYSTEM", "key"))
        grid(self.content, 2, [
            button("Wi-Fi", lambda: self.term("wifi"), "network-wireless-symbolic"),
            button("Controller", lambda: self.run("jstest-gtk"), "input-gaming-symbolic"),
            button("Rain benchmark", lambda: self.run("rain"), "media-playback-start-symbolic"),
            button("Performance", lambda: self.term("htop"), "computer-symbolic")])


def main(session_renderer=None):
    GLib.set_prgname("MeshHome")
    GLib.set_application_name("MeshTor")
    Gdk.set_program_class("MeshHome")
    desktop = Desktop(session_renderer)
    Gtk.main()
