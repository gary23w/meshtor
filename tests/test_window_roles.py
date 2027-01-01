"""Offline tests for the names and icons in the window switcher."""
import os
from pathlib import Path
import sys
import unittest

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import appearance
import identity
import layout
from window_roles import APPLICATIONS, CONSOLES, terminal


class WindowRoles(unittest.TestCase):
    def test_launcher_and_console_artwork(self):
        for app, pair in layout.PIN_ICONS.items():
            if app != "agent-garrett":
                self.assertEqual(pair, APPLICATIONS[app])
        for label, glyph in (*APPLICATIONS.values(), *CONSOLES.values()):
            self.assertTrue(label)
            self.assertIn(glyph, identity.GLYPHS)
        self.assertTrue({"privacy", "orbit", "rain", "wifi"} <= identity.GLYPHS.keys())

    def test_console_role_does_not_depend_on_arguments(self):
        for palette in appearance.THEMES.values():
            for command, (title, icon) in CONSOLES.items():
                with self.subTest(command=command, theme=palette.label):
                    cmd = ["/usr/local/bin/" + command, "private-value", "--title=unexpected"]
                    args = terminal(*cmd, palette=palette)
                    options = args[:args.index("--execute")]
                    self.assertIn("--title=" + title, options)
                    self.assertIn("--icon=" + palette.app_icon(icon), options)
                    self.assertIn("--dynamic-title-mode=none", options)
                    self.assertNotIn("private-value", " ".join(options))
                    self.assertEqual(args[len(options)+1:], cmd)

    def test_related_windows_stay_distinct(self):
        for command, title in [((), "Terminal"), (("apps",), "Software"),
                               (("apps", "--shared"), "Shared apps"),
                               (("apps", "--install", "name"), "Install software")]:
            self.assertIn("--title=" + title, terminal(*command))
        self.assertIn("--title=Neovim · Garrett", terminal("/usr/bin/nvim", managed=True))
        self.assertIn("--title=Terminal · Project", terminal(directory="/tmp/project"))
        self.assertIn("--title=Terminal", terminal("unknown-private-tool"))


@unittest.skipUnless(os.environ.get("MESHTOR_TEST_DISPLAY") and
                     os.environ.get("MESHTOR_TEST_DISPLAY") == os.environ.get("DISPLAY"),
                     "Needs an isolated desktop display")
class DesktopWindows(unittest.TestCase):
    def test_document_labels_are_stable(self):
        import app_windows
        for app, raw, expected in (
            ("Pcmanfm", "pcmanfm", "pcmanfm"),
            ("Pcmanfm", "Downloads", "Files · Downloads"),
            ("Geany", "*notes.py - Geany", "Editor · *notes.py"),
            ("Mousepad", "Untitled 1 - Mousepad", "Text editor · Untitled 1"),
            ("Xarchiver", "xarchiver 0.5.4.25", "Archives"),
            ("Xfce4-terminal", "My session", "My session"),
            ("Geany", "Save as", "Save as"),
        ):
            with self.subTest(app=app):
                self.assertEqual(app_windows.caption(app, raw), expected)
                self.assertEqual(app_windows.caption(app, expected), expected)

    def test_child_does_not_replace_the_parent_icon(self):
        from unittest.mock import patch
        import tkinter as tk
        import desk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        mark = str(LIB / "browser/mark.png")
        with patch.object(appearance.Theme, "app_icon", return_value=mark):
            desk.init(root, "Chat", 500, 320, "chat")
            original = root._icon
            child = tk.Toplevel(root)
            desk.init(child, "Private files", 500, 320, "files")
            self.assertEqual(child.title(), "Private files")
            self.assertIsNot(child._icon, original)
            self.assertIs(root._icon, original)
            sibling = tk.Toplevel(root)
            desk.init(sibling, "Saved networks", 500, 320)
            self.assertIs(sibling._icon, original)

    def test_managed_web_has_a_distinct_label(self):
        from unittest.mock import patch
        import web
        with patch.object(web.WebTabs, "add"), patch.object(web.WebTabs, "finish"):
            window = web.WebTabs(managed=True).window
            try:
                self.assertEqual(window.get_title(), "Web · Control")
                self.assertEqual(window.get_role(), "garrett-browser")
            finally:
                window.destroy()
