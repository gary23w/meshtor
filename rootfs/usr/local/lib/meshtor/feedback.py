"""Keep GTK's separate X11 tooltip windows tied to the active app."""
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

_expiry = None


def dismiss(*_):
    # A disabled button, an unmapped tab or another app taking focus can
    # swallow the leave event. Only dismiss tooltips belonging to this process.
    global _expiry
    if _expiry is not None:
        GLib.source_remove(_expiry)
        _expiry = None
    for popup in Gtk.Window.list_toplevels():
        if popup.get_visible() and popup.get_type_hint() == Gdk.WindowTypeHint.TOOLTIP:
            popup.hide()
    return False


def _expired():
    global _expiry
    _expiry = None
    return dismiss()


def watch(window):
    for signal in ("focus-out-event", "unmap", "button-press-event", "key-press-event"):
        window.connect(signal, dismiss)


def _query(widget, x, y, keyboard, tooltip):
    global _expiry
    top = widget.get_toplevel()
    if not (widget._hint and isinstance(top, Gtk.Window) and top.is_active() and widget.is_sensitive()
            and widget.get_mapped() and not widget.get_state_flags() & Gtk.StateFlags.ACTIVE):
        return False
    tooltip.set_text(widget._hint)
    # A single timer per GTK process covers lost pointer-leave events too.
    if _expiry is not None:
        GLib.source_remove(_expiry)
    _expiry = GLib.timeout_add(3000, _expired)
    return True


def hint(widget, text):
    """Keep descriptions accessible even when a hover cannot open a tip."""
    widget.get_accessible().set_description(text)
    if not hasattr(widget, "_hint"):
        widget.set_has_tooltip(True)
        widget.connect("query-tooltip", _query)
        widget.connect("button-press-event", dismiss)
        widget.connect("unmap", dismiss)
        widget.connect("notify::sensitive", dismiss)
    widget._hint = text
