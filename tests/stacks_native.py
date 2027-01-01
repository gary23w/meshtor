"""Exercise the native picker and Private startup on an isolated display."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

if (__name__ != "__main__" or not os.environ.get("DISPLAY")
        or os.environ.get("MESHTOR_TEST_DISPLAY") != os.environ["DISPLAY"]):
    raise SystemExit("Use a private MESHTOR_TEST_DISPLAY for this check.")

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "rootfs/usr/local/lib/meshtor")]
import appearance
from build_stack import compile_design
import desktop
from gi.repository import Gtk, GLib
import private_start
import stacks
import studio


def widgets(box):
    for child in box.get_children():
        yield child
        if isinstance(child, Gtk.Container):
            yield from widgets(child)


with tempfile.TemporaryDirectory() as home, patch.object(appearance, "path", return_value=Path(home)/"appearance"):
    designs = [compile_design(ROOT/"profiles"/folder) for folder in ("harbour", "press")]
    for pack in designs:
        stacks.save_download(stacks.identifier(pack), pack)
    desk = desktop.Desktop()
    desk.go("Settings")
    picker = next(x for x in widgets(desk.content) if isinstance(x, Gtk.ComboBoxText))
    assert picker.get_active_id() == "personal"
    for pack in designs:
        picker.set_active_id(stacks.identifier(pack))
        assert desk.custom == pack["desktop"]
        assert studio.Look("chat").code == pack["looks"]["chat"]
        assert studio.Look("mail").code == pack["looks"]["mail"]
    picker.set_active_id("personal")
    assert not desk.custom
    desk.window.hide()
    print("Desktop picker and native prints passed")

    config = dict(generation="a"*24, saved=[["b"*32, "Quay"]], storage=True)
    with patch.object(private_start.Client, "_status", return_value=config), \
         patch.object(private_start.Client, "connect") as connect:
        def skip():
            dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title()=="Private Internet")
            dialog.response(Gtk.ResponseType.CANCEL)
            return False
        GLib.timeout_add(90, skip)
        private_start.main()
        connect.assert_not_called()

        def choose():
            dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title()=="Private Internet")
            picker = next(x for x in widgets(dialog) if isinstance(x, Gtk.ComboBoxText))
            if not picker.get_visible():
                return True
            picker.set_active_id("b"*32)
            dialog.response(Gtk.ResponseType.OK)
            return False
        GLib.timeout_add(70, choose)
        GLib.timeout_add_seconds(4, Gtk.main_quit)
        private_start.main()
        connect.assert_called_once_with("a"*24, "b"*32, "", "", False, True)
        print("Private startup choice and default design passed")
