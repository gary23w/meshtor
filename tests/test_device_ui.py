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
        self.desk = MagicMock(content=desktop.column(), device_reads={}, renderer_info=None,
                              session_renderer=None, compact=False)
        self.desk.later.side_effect = lambda task, ready: ready(task())
        self.addCleanup(lambda: self.desk.content.destroy())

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

    def test_trial_reports_active_shape_then_rechecks_after_revert(self):
        ui = self.ui
        self.desk.previewing = False
        screens = ui.modes.displays("Virtual-1 connected primary 1280x800+0+0\n"
                                    "  1280x800_120 120.00*\n  1280x960 60.00\n")
        with patch.object(ui.modes, "query", return_value=screens) as query, \
                patch.object(ui.modes, "saved", return_value={}), patch.object(ui, "BOOT", []), \
                patch.object(ui.subprocess, "Popen") as start:
            panel = ui.DevicePanel(self.desk, "Display")
            previous = panel.current_mode.get_text()
            self.assertIn("16:10", previous)
            start.return_value.stdout.readline.side_effect = [b"ready\n", b"reverted\n"]

            def revert(name, mode):
                self.assertEqual(panel.current_mode.get_text(), "Preview   1280 × 960  ·  60 Hz  ·  4:3")
                self.assertNotIn("Applying", panel.notice.get_text())
                return False

            with patch.object(panel, "confirm", side_effect=revert) as confirm:
                panel.preview("Virtual-1", ("1280x960", "60.00"))
                confirm.assert_called_once()
            self.assertEqual(panel.current_mode.get_text(), previous)
            query.assert_called_with(current=False)
            start.return_value.stdin.write.assert_not_called()

    def test_grouped_virtual_timings_and_safe_graphics(self):
        modes = self.ui.modes
        screens = modes.displays("Virtual-1 connected primary 1280x800+0+0\n"
                                 "  1280x800 74.99 +\n  800x600 60.32\n  1280x800_120 120.00*\n")
        with patch.object(modes, "query", return_value=screens), patch.object(modes, "saved", return_value={}), \
                patch.object(self.ui, "BOOT", []):
            panel = self.ui.DevicePanel(self.desk, "Display")
            size = self.get("Resolution")
            rate = self.get("Refresh rate")
            self.assertEqual(len(size.model), 2)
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

    def test_repeated_tabs_share_pending_read_and_refresh_reprobes(self):
        import desktop
        modes = self.ui.modes
        screens = modes.displays("Virtual-1 connected 1280x800+0+0\n"
                                 "  800x600 60.32\n  640x480 60.00\n  1280x800_120 120.00*\n")
        queued = []
        self.desk.later.side_effect = lambda job, ready: queued.append((job, ready))
        with patch.object(modes, "query", return_value=screens) as query, \
                patch.object(modes, "saved", return_value={}), patch.object(modes, "apply") as apply:
            for _ in range(12):
                self.desk.content.destroy()
                self.desk.content = desktop.column()
                self.ui.DevicePanel(self.desk, "Display")
            self.assertEqual(len(queued), 1)
            job, done = queued.pop()
            done(job())
            query.assert_called_once_with(current=True)
            self.assertFalse(self.desk.device_reads)
            size = self.get("Resolution")
            self.assertEqual([r[0] for r in size.model], ["1280 × 800", "800 × 600", "640 × 480"])
            size.clicked()
            self.assertEqual(size.stack.get_visible_child_name(), "choices")
            size.view.cancel_choice()
            self.assertEqual(size.get_label(), "1280 × 800")
            size.clicked()
            size.view.row_activated(self.ui.Gtk.TreePath.new_from_indices([2]), size.view.get_column(0))
            self.assertEqual(size.get_label(), "640 × 480")
            self.assertEqual(size.stack.get_visible_child_name(), "controls")
            for index in [1, 2, 0] * 10:
                size.set_active(index)
            self.get("Refresh displays").clicked()
            job, done = queued.pop()
            done(job())
            query.assert_called_with(current=False)
            apply.assert_not_called()

    def test_background_renderer_result_survives_tab_switch(self):
        ui = self.ui
        work = []
        self.desk.later.side_effect = lambda job, ready: work.append((job, ready))
        result = MagicMock(returncode=0, stdout="OpenGL renderer string: virgl\n")
        with patch.object(ui.subprocess, "run", return_value=result) as probe, \
                patch.object(ui.rendering, "preferences", return_value=ui.rendering.Preferences()):
            panel = ui.DevicePanel(self.desk, "Graphics")
            job, done = work.pop()
            panel.show_page("Sound")
            done(job())
            self.assertEqual(self.desk.renderer_info[1], "virgl")
            self.assertEqual(panel.page, "Sound")
            panel.show_page("Graphics")
            self.assertNotIn("graphics", self.desk.device_reads)
            probe.assert_called_once()

    def test_failed_renderer_probe_can_retry(self):
        ui = self.ui
        result = MagicMock(returncode=1, stdout="OpenGL renderer string: incomplete\n")
        with patch.object(ui.subprocess, "run", return_value=result) as probe, \
                patch.object(ui.rendering, "preferences", return_value=ui.rendering.Preferences()):
            panel = ui.DevicePanel(self.desk, "Graphics")
            self.assertIsNone(self.desk.renderer_info)
            with patch.object(ui.sound, "read", return_value=None):
                panel.show_page("Sound")
            result.returncode = 0
            result.stdout = "OpenGL renderer string: virgl\n"
            panel.show_page("Graphics")
            self.assertEqual(self.desk.renderer_info[1], "virgl")
            self.assertEqual(probe.call_count, 2)

    def test_renderer_probe_shared_and_expires(self):
        import desktop
        result = MagicMock(returncode=0, stdout="OpenGL renderer string: virtio\n")
        with patch.object(self.ui.subprocess, "run", return_value=result) as probe, \
                patch.object(self.ui.rendering, "preferences", return_value=self.ui.rendering.Preferences()):
            for _ in range(3):
                self.desk.content.destroy()
                self.desk.content = desktop.column()
                self.ui.DevicePanel(self.desk, "Graphics")
            self.assertEqual(probe.call_count, 1)
            self.desk.renderer_info = (self.ui.time.monotonic() - 31, "old")
            self.ui.DevicePanel(self.desk, "Graphics")
            self.assertEqual(probe.call_count, 2)

    def test_virtual_session_reuses_controls_but_checks_current_devices(self):
        ui = self.ui
        self.desk.session_renderer = "virgl (test)"
        original = ui.modes.displays("Virtual-1 connected 1280x800+0+0\n  1280x800 120.00*\n")
        changed = ui.modes.displays("Virtual-1 connected 800x600+0+0\n  800x600 60.00*\n")
        devices = {ui.sound.OUTPUT: ([], None), ui.sound.INPUT: ([], None)}
        with patch.object(ui.modes, "query", return_value=original) as query, \
                patch.object(ui.modes, "saved", return_value={}), \
                patch.object(ui.sound, "read", return_value=devices) as read, \
                patch.object(ui.subprocess, "run") as glx:
            panel = ui.DevicePanel(self.desk, "Display")
            size = self.get("Resolution")
            panel.show_page("Graphics")
            gpu = self.get("Hardware acceleration")
            panel.show_page("Sound")
            mixer = self.get("Advanced mixer")
            for _ in range(3):
                for page in ("Display", "Graphics", "Sound"):
                    panel.show_page(page)
            self.assertIs(size, self.get("Resolution"))
            self.assertIs(gpu, self.get("Hardware acceleration"))
            self.assertIs(mixer, self.get("Advanced mixer"))
            glx.assert_not_called()
            self.assertEqual(query.call_count, 4)
            self.assertEqual(read.call_count, 4)
            query.return_value = changed
            panel.show_page("Display")
            self.assertIsNot(size, self.get("Resolution"))
            self.assertEqual(self.get("Resolution").get_label(), "800 × 600")

    def test_tabs_keep_focus_and_ignore_a_late_read_from_a_different_page(self):
        modes = self.ui.modes
        screens = modes.displays("Virtual-1 connected 1280x800+0+0\n"
                                 "  800x600 60.32\n  1280x800_120 120.00*\n")
        queued = []
        self.desk.later.side_effect = lambda job, ready: queued.append(ready)
        with patch.object(modes, "saved", return_value={}):
            panel = self.ui.DevicePanel(self.desk, "Display")
            display = panel.tabs["Display"]
            panel.tabs["Sound"].clicked()
            display.clicked()
            self.assertEqual(len(queued), 2)
            queued[0](screens)
            queued[1](None)
            resolution = self.get("Resolution")
            resolution.set_active(1)
            display.clicked()
            self.assertIs(self.get("Resolution"), resolution)
            self.assertEqual(resolution.get_label(), "800 × 600")
            self.assertIsNone(self.get("Advanced mixer"))
            self.desk.go.assert_not_called()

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
