"""Offline Loom preferences, privacy controls and Start size contracts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import appearance
import desktop_print
import start_panel
import vm_clipboard


class PersonalDesktop(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(appearance, "path", return_value=self.home / "appearance"))
        if os.name == "nt":
            self.enterContext(patch("durable.sync_folder"))

    def test_default_is_solid_and_optional_images_stay_available(self):
        import backgrounds
        import wallpaper
        self.assertEqual(set(backgrounds.BUILTINS), {"emerald", "eclipse"})
        with patch.object(wallpaper.subprocess, "run") as paint:
            wallpaper.default(appearance.resolve("Standard"), (3840, 2160))
            paint.assert_called_once_with(["xsetroot", "-solid", "#100e17"], timeout=2)

    def test_paper_colors_and_type(self):
        for key, theme in appearance.papers().items():
            choice = appearance.Personal(paper=key, face="Tinos", scale=150, pixels=18)
            appearance.save_personal(choice)
            self.assertEqual(appearance.personal(), choice)
            final = desktop_print.palette("Standard", None)
            self.assertEqual((final.face, final.heading, final.pixels), ("Tinos", "Tinos", 18))
            self.assertEqual(final.bg, theme.bg)
            for color in (final.accent, final.text):
                for surface in (final.bg, final.panel, final.raised):
                    self.assertGreaterEqual(appearance.contrast(color, surface), 4.5)
            self.assertEqual(final.accent, appearance.browser_look("Standard")["colors"][6])
            self.assertEqual(appearance.resolve("0rcus"), appearance.THEMES["0rcus"])
            self.assertIsNone(appearance.browser_look("Agent Garrett"))
        custom = appearance.Personal(accent="#ffca66", text="#ffefea")
        appearance.save_personal(custom)
        self.assertEqual(appearance.resolve("Standard").accent, "#ffca66")
        self.assertEqual(appearance.resolve("Standard").text, "#ffefea")

    def test_invalid_settings_do_not_enter_profiles(self):
        for change in (dict(paper=[]), dict(paper="external"), dict(face="Arial';}"),
                       dict(scale=True), dict(scale=401), dict(compact=1), dict(pixels=11),
                       dict(text="#101c24"), dict(accent="#344452"), dict(accent="red"),
                       dict(text="#000000\nexec"), dict(text=None)):
            bad = appearance.Personal(**change)
            with self.assertRaises(ValueError):
                appearance.save_personal(bad)
            (self.home / "loom.json").write_text(json.dumps(bad._asdict()))
            self.assertEqual(appearance.personal(), appearance.Personal())
        for raw in (b"{"*513, b"null", b"\xff", b'{"script":"x"}'):
            (self.home / "loom.json").write_bytes(raw)
            self.assertEqual(appearance.personal(), appearance.Personal())

    def test_selections_and_panel(self):
        self.assertFalse(appearance.shield())
        appearance.save_shield(True)
        root = Mock()
        root.clipboard_get.return_value = "fixture"
        for request in (b"GET\n", vm_clipboard.encode("sent")):
            self.assertEqual(vm_clipboard.exchange(root, request, appearance.shield()), b"EMPTY\n")
        self.assertFalse(root.mock_calls)
        raw = (b'<font place="ActiveWindow"><name>Arimo</name><size>13</size></font>',
               b"task_text = 1\ntask_tooltip = 1\npanel_size = 100% 38\n")
        rc, bar = desktop_print.fit_profiles(raw, appearance.resolve("Standard"), 200, True)
        self.assertIn(b"<size>26</size>", rc)
        self.assertIn(b"task_text = 0", bar)
        self.assertIn(b"task_tooltip = 0", bar)
        self.assertIn(b"panel_size = 100% 76", bar)
        for name in ("Mist", "Salt"):
            light = appearance.loom(appearance.Personal(paper=name))
            _, light_bar = desktop_print.fit_profiles(raw, light, 100, False)
            self.assertIn(b"launcher_icon_asb = 100 -100 -100", light_bar)
        appearance.save_shield(False)
        self.assertEqual(vm_clipboard.exchange(root, b"GET\n", appearance.shield()), vm_clipboard.encode("fixture"))
        self.assertEqual(vm_clipboard.exchange(root, vm_clipboard.encode("sent"), False), b"OK\n")
        root.clipboard_append.assert_called_once_with("sent", type="UTF8_STRING")
        (self.home / "screen-privacy").write_bytes(b"?")
        self.assertTrue(appearance.shield())

    @unittest.skipUnless(sys.platform == "linux", "Exercise the Debian launcher on Linux")
    def test_local_steam_bootstrap_uses_the_debian_destination(self):
        archive = "steam_1.0.0.83.tar.gz"
        source = self.home / "Downloads" / archive
        target = self.home / ".steam/debian-installation/deb-installer" / (archive + ".123")
        source.parent.mkdir()
        target.parent.mkdir(parents=True)
        source.write_bytes(b"debian-verifies-this-after-copy")
        subprocess.run(["/bin/bash", LIB / "steam-source/curl", "-o", target,
                        "https://repo.steampowered.com/steam/archive/beta/" + archive],
                       env={"HOME": str(self.home), "PATH": "/usr/bin:/bin",
                            "https_proxy": "http://127.0.0.1:1"}, check=True, capture_output=True)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        wrapper = (ROOT / "rootfs/usr/local/bin/mesh-steam").read_text()
        self.assertIn("PROXYCHAINS_CONF_FILE=/usr/local/lib/meshtor/steam-proxy.conf", wrapper)
        self.assertIn("/usr/games/steam -tcp", wrapper)
        self.assertIn("socks5 127.0.0.1 9150", (LIB / "steam-proxy.conf").read_text())

    def test_geometry(self):
        for w, h in ((320, 240), (480, 320), (640, 480), (800, 600), (1024, 768),
                     (1280, 720), (1080, 1920), (1920, 1080), (2560, 1440),
                     (3840, 2160), (5120, 1440), (7680, 4320)):
            for top in (True, False):
                for choice in appearance.SCALES:
                    scale = start_panel.scale_for(w, h, choice)
                    x, y, width, height = start_panel.geometry(w, h, top=top, scale=scale)
                    bar = start_panel.bar_height(scale)
                    self.assertGreater(min(width, height), 0)
                    self.assertLessEqual(x + width, w - 8)
                    self.assertLessEqual(y + height, h - 8 if top else h - bar - 8)
                    self.assertGreaterEqual(y, bar + 8 if top else 8)
        self.assertGreater(start_panel.geometry(1280, 800)[2], 900)
        self.assertEqual(start_panel.scale_for(3840, 2160), 200)
        self.assertEqual(start_panel.scale_for(5120, 1440), 125)

    @unittest.skipUnless(os.getenv("MESHTOR_TEST_DISPLAY") and
                         os.getenv("MESHTOR_TEST_DISPLAY") == os.getenv("DISPLAY")
                         and Path("/usr/share/pixmaps/meshtor-standard.png").exists(),
                         "Use a disposable MeshTor test display")
    def test_editor_preview_reset_apply_and_shield(self):
        import desktop
        from gi.repository import Gtk
        self.enterContext(patch.object(desktop.Desktop, "index_apps"))
        self.enterContext(patch.object(desktop_print, "read", return_value=None))
        desk = desktop.Desktop()
        self.addCleanup(desk.pool.shutdown)
        self.addCleanup(desk.window.destroy)

        def get(title):
            def visit(widget):
                if not isinstance(widget, Gtk.Label) and widget.get_accessible().get_name() == title:
                    return widget
                if isinstance(widget, Gtk.Container):
                    for child in widget.get_children():
                        if found := visit(child):
                            return found
            item = visit(desk.content)
            self.assertIsNotNone(item, title)
            return item

        desk.go("Settings", device="Loom")
        get("Moss palette").clicked()
        get("Text hex color").set_text("#111111")
        self.assertFalse(get("Apply Loom").get_sensitive())
        self.assertFalse((self.home / "loom.json").exists())
        get("Reset preview").clicked()
        self.assertTrue(get("Apply Loom").get_sensitive())
        get("Salt palette").clicked()
        get("Typeface").set_active_id("Tinos")
        get("Text size").set_active_id("16")
        get("Apply Loom").clicked()
        self.assertEqual(desk.page, "Home")
        self.assertEqual(desk.palette.face, "Tinos")
        self.assertEqual(appearance.personal().paper, "Salt")
        desk.go("Privacy")
        desk.update(dict(peers=7, connected=True, web=True))
        get("Screen privacy").set_active(True)
        self.assertTrue(appearance.shield())
        desk.go("Home")
        self.assertNotIn("7", desk.flag.get_text())
        self.assertNotIn("7", desk.indicator.get_text())


if __name__ == "__main__":
    unittest.main()
