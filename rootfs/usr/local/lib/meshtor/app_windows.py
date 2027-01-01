"""Match the packaged desktop utilities to their launchers in Openbox and tint2."""
from array import array
import ctypes as c
from functools import lru_cache

import gi
gi.require_version("GdkX11", "3.0")
gi.require_version("Wnck", "3.0")
from gi.repository import GdkPixbuf, GdkX11, GLib, Wnck
from window_roles import APPLICATIONS


# Only main windows of the shipped utilities. Leave file pickers, authentication
# dialogs, downloaded apps and user-created terminals in charge of their titles.
CLASSES = {
    "Pcmanfm": "pcmanfm", "Geany": "geany", "Mousepad": "org.xfce.mousepad",
    "Galculator": "galculator", "Atril": "atril", "Ristretto": "org.xfce.ristretto",
    "Xarchiver": "xarchiver", "pavucontrol": "org.pulseaudio.pavucontrol",
    "Jstest-gtk": "jstest-gtk", "Tint2conf": "tint2conf", "XTerm": "debian-xterm",
    "UXTerm": "debian-uxterm", "Xfce4-terminal": "xfce4-terminal",
}
DEFAULT_TITLES = {
    "Galculator": "galculator", "Atril": "Atril Document Viewer", "Ristretto": "Image Viewer",
    "pavucontrol": "Volume Control", "Jstest-gtk": "Joystick Preferences",
    "Tint2conf": "Tint2 panel themes", "XTerm": "xterm", "UXTerm": "uxterm",
}


def caption(app, title):
    """Keep the document, current folder and modified flag when a window changes."""
    label = APPLICATIONS[CLASSES[app]][0]
    if title == label or title.startswith(label + " · "):
        return title
    if app == "Pcmanfm":
        # GTK maps the window with the executable name before the folder is
        # ready. Replacing that placeholder can race its first real caption.
        if title == "pcmanfm":
            return title
        return f"{label} · {title}" if title else label
    if app in ("Geany", "Mousepad", "Atril", "Ristretto", "Xarchiver"):
        for suffix in (f" - {app}", f" – {app}", f" — {app}", f" - {label}"):
            if title.endswith(suffix):
                return f"{label} · {title[:-len(suffix)]}"
    if title == DEFAULT_TITLES.get(app):
        return label
    if app == "Xarchiver" and title.startswith("xarchiver ") and title.split(" ", 1)[1].replace(".", "").isdigit():
        return label
    return title


@lru_cache(maxsize=48)
def icon_bytes(path):
    """EWMH _NET_WM_ICON stores width, height and unpremultiplied ARGB words."""
    image = GdkPixbuf.Pixbuf.new_from_file(path)
    if not image.get_has_alpha():
        image = image.add_alpha(False, 0, 0, 0)
    data = image.get_pixels()
    width, height = image.get_width(), image.get_height()
    words = array("I", [width, height])
    for y in range(height):
        start = y * image.get_rowstride()
        for i in range(start, start + 4 * width, 4):
            r, g, b, a = data[i:i+4]
            words.append(a << 24 | r << 16 | g << 8 | b)
    return words.tobytes()


class AppWindows:
    """Use Home's existing event loop. No timer, title log or background helper."""
    def __init__(self, palette):
        self.palette = palette
        self.display = _xcb.xcb_connect(None, None)
        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()
        self.screen.connect("window-opened", self.opened)
        for window in self.screen.get_windows():
            self.opened(self.screen, window)

    def close(self):
        if self.display:
            _xcb.xcb_disconnect(self.display)
            self.display = None

    @staticmethod
    def utility(window):
        if (window.get_window_type() != Wnck.WindowType.NORMAL or window.is_skip_tasklist()
                or window.get_transient() or (window.get_role() or "").startswith("meshtor-")):
            return None
        app = window.get_class_group_name()
        return app if app in CLASSES else None

    def opened(self, screen, window):
        if self.utility(window):
            self.decorate(window, icon=True)
            window.connect("name-changed", self.decorate)

    def theme(self, palette):
        if palette.variant != self.palette.variant:
            self.palette = palette
            for window in self.screen.get_windows():
                self.decorate(window, icon=True)

    def decorate(self, window, icon=False):
        app = self.utility(window)
        if not app:
            return
        current = window.get_name()
        title = caption(app, current)
        if title != current:
            self.change(window, "_NET_WM_NAME", "UTF8_STRING", 8, title.encode())
        if icon:
            try:
                data = icon_bytes(self.palette.app_icon(APPLICATIONS[CLASSES[app]][1]))
            except GLib.Error:
                return  # Preserve the program's icon on older installations.
            self.change(window, "_NET_WM_ICON", "CARDINAL", 32, data)

    def change(self, window, prop, kind, bits, data):
        if self.display:
            atom = GdkX11.x11_get_xatom_by_name
            cookie = _xcb.xcb_change_property_checked(
                self.display, 0, window.get_xid(), atom(prop), atom(kind), bits, len(data) * 8 // bits, data)
            _xcb.xcb_discard_reply(self.display, cookie)
            _xcb.xcb_flush(self.display)


# GTK only supports setting icon lists on windows it owns. Use one separate
# XCB connection for the two standard X11 properties on external windows.
# A window closing mid-update cannot raise a fatal X error in Home.
_xcb = c.CDLL("libxcb.so.1")
_xcb.xcb_connect.argtypes = [c.c_char_p, c.c_void_p]
_xcb.xcb_connect.restype = c.c_void_p
_xcb.xcb_change_property_checked.argtypes = [c.c_void_p, c.c_uint8, c.c_uint32, c.c_uint32,
                                              c.c_uint32, c.c_uint8, c.c_uint32, c.c_void_p]
_xcb.xcb_change_property_checked.restype = c.c_uint32
_xcb.xcb_discard_reply.argtypes = [c.c_void_p, c.c_uint32]
_xcb.xcb_discard_reply.restype = None
_xcb.xcb_flush.argtypes = _xcb.xcb_disconnect.argtypes = [c.c_void_p]
_xcb.xcb_disconnect.restype = None
