"""Exercise native Settings on a private GTK display, with no host device writes."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.getenv("MESHTOR_TEST_DISPLAY") and
                     os.getenv("MESHTOR_TEST_DISPLAY") == os.getenv("DISPLAY"),
                     "Use a private display for GTK checks")
class DeviceControls(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
        import desktop
        import devices_ui as ui
        self.ui = ui
        self.desk = MagicMock(content=desktop.column())
        self.desk.later.side_effect = lambda task, ready: ready(task())
        self.addCleanup(self.desk.content.destroy)

    def get(self, title):
        def visit(widget):
            if (not isinstance(widget, self.ui.Gtk.Label) and
                    widget.get_accessible().get_name() == title):
                return widget
            if isinstance(widget, self.ui.Gtk.Container):
                for child in widget.get_children():
                    found = visit(child)
                    if found:
                        return found
        return visit(self.desk.content)

    def test_grouped_virtual_timings_and_safe_graphics(self):
        modes = self.ui.modes
        screens = modes.displays("Virtual-1 connected primary 1280x800+0+0\n"
                                 "  1280x800 74.99 +\n  800x600 60.32\n  1280x800_120 120.00*\n")
        with patch.object(modes, "query", return_value=screens), patch.object(modes, "saved", return_value={}), \
                patch.object(self.ui, "BOOT", []):
            panel = self.ui.DevicePanel(self.desk, "Display")
            size = self.get("Resolution")
            rate = self.get("Refresh rate")
            self.assertEqual(len(size.get_model()), 2)
            self.assertEqual(rate.get_active_text(), "120 Hz")
            self.assertFalse(self.get("Apply display").get_sensitive())
            size.set_active(1)
            self.assertEqual(rate.get_active_text(), "60.32 Hz")
            self.get("Preferred mode").clicked()
            self.assertEqual(rate.get_active_text(), "74.99 Hz")
            with patch.object(panel, "preview") as preview:
                self.get("Apply display").clicked()
                preview.assert_called_once_with("Virtual-1", ("1280x800", "74.99"))
            with patch.object(self.ui, "BOOT", ["nomodeset"]):
                panel.load_display()
                for title in ["Resolution", "Refresh rate", "Preferred mode", "Apply display"]:
                    self.assertFalse(self.get(title).get_sensitive())

    def test_enter_prefers_the_requested_settings_page_over_a_mixer(self):
        import desktop
        self.desk.apps = [("Volume Control", MagicMock(), False, "volume control sound")]
        for term, section in [("volume", "Sound"), ("gpu", "Graphics"), ("resolution", "Display"),
                              ("sound settings", "Sound"), ("refresh rate", "Display")]:
            self.desk.search.get_text.return_value = term
            title, action, _ = desktop.Desktop.matches(self.desk)[0]
            self.assertEqual(title, section + " settings")
            action()
            self.desk.go.assert_called_with("Settings", device=section)
        self.desk.search.get_text.return_value = "volume control"
        self.assertEqual(desktop.Desktop.matches(self.desk)[0][0], "Volume Control")

    def test_graphics_controls_and_benchmark_do_not_apply_a_mode(self):
        r = self.ui.rendering
        with patch.dict(os.environ, {}, clear=True), patch.object(r, "save") as save, \
                patch.object(r, "preferences", return_value=r.Preferences()), \
                patch.object(self.ui.subprocess, "run", return_value=MagicMock(stdout="")), \
                patch.object(self.ui.modes, "apply") as apply:
            self.ui.DevicePanel(self.desk, "Graphics")
            self.get("Hardware acceleration").set_active(False)
            self.assertFalse(self.get("GPU compositing in Web").get_sensitive())
            self.get("Window buffering").set_active(2)
            save.assert_called_with(r.Preferences(False, True, "0"))
            self.get("Run at 200 FPS").clicked()
            self.desk.run.assert_called_once_with("rain", "--target", "200")
            apply.assert_not_called()

    def test_mute_disables_test_and_slider_updates_are_coalesced(self):
        sound = self.ui.sound
        device = sound.Device("5", 130, "speakers", "Speakers", sound.OUTPUT)
        devices = {sound.OUTPUT: ([device], (35, True)), sound.INPUT: ([], None)}
        with patch.object(sound, "read", return_value=devices), patch.object(sound, "change") as change:
            self.ui.DevicePanel(self.desk, "Sound")
            self.assertIsNone(self.get("Mute microphone"))
            self.assertFalse(self.get("Test sound").get_sensitive())
            change.return_value = (35, False)
            self.get("Mute output").set_active(False)
            self.assertTrue(self.get("Test sound").get_sensitive())
            queued = []
            self.desk.later.side_effect = lambda task, ready: queued.append((task, ready))
            for n in [16, 30, 54, 45]:
                self.get("Output volume").set_value(n)
            self.assertEqual(len(queued), 1)
            for expected in [16, 45]:
                change.return_value = (expected, False)
                job, done = queued.pop(0)
                done(job())
                change.assert_called_with(device, "volume", expected)
            self.assertFalse(queued)

    def test_no_audio_still_offers_mixer_and_refresh(self):
        sound = self.ui.sound
        blank = {sound.OUTPUT: ([], None), sound.INPUT: ([], None)}
        with patch.object(sound, "read", side_effect=[blank, OSError("Not connected")]):
            self.ui.DevicePanel(self.desk, "Sound")
            self.assertIsNone(self.get("Output volume"))
            self.get("Refresh devices").clicked()
            self.get("Advanced mixer").clicked()
            self.desk.run.assert_called_once_with("pavucontrol")
