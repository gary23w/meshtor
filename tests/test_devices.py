"""Offline hardware policy checks. Never change the host screen or sound."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tools"))
import display_modes as display
import backgrounds
import live_pair
import rendering
import sound


BEFORE = """Screen 0: minimum 320 x 200, current 1280 x 800, maximum 8192 x 8192
Virtual-1 connected primary 1280x800+0+0 (normal left inverted right x axis y axis)
   1280x800  74.99 +
   1920x1080 60.00 59.94
   1280x800_120 120.00*
DP-1 disconnected
   640x480 60.00*
DP-2 connected (normal left inverted right x axis y axis)
   800x600 60.32
"""
AFTER = BEFORE.replace("120.00*", "120.00").replace("59.94", "59.94*")
SECOND = "HDMI-1 connected 1920x1080+1280+0\n   1920x1080  60.00*+\n"
PORT = "Virtual-1"
CHOICE = ("1920x1080", "59.94")


class Preferences(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, "home", return_value=Path(home)))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        if os.name != "posix":
            self.enterContext(patch("durable.sync_folder"))


class Background(Preferences):
    def test_placement_including_portrait_and_crop(self):
        place = backgrounds.placement
        self.assertEqual(place(400, 300, 1280, 800, "fill"), (0, -80, 1280, 960))
        self.assertEqual(place(400, 300, 1280, 800, "fit"), (106, 0, 1067, 800))
        self.assertEqual(place(400, 300, 1280, 800, "stretch"), (0, 0, 1280, 800))
        self.assertEqual(place(300, 900, 1280, 800, "center"), (490, -50, 300, 900))

    def test_only_local_images_and_normalised_ids(self):
        self.assertEqual(backgrounds.current(), backgrounds.DEFAULT)
        for name in ("../../file", "/tmp/another", "photo-4", "photo-" + "a"*23 + "/"):
            with self.assertRaises(ValueError):
                backgrounds.image(name)
        for key in backgrounds.BUILTINS:
            image = ROOT / "rootfs" / backgrounds.image(key).relative_to("/")
            with image.open("rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        name = "photo-" + "a"*24
        saved = backgrounds.image(name)
        saved.parent.mkdir(parents=True)
        saved.write_bytes(b"example")
        backgrounds.save(name, "fit")
        self.assertEqual(backgrounds.current(), (name, "fit"))
        self.assertIn(name, backgrounds.choices())
        saved.unlink()
        self.assertEqual(backgrounds.current(), backgrounds.DEFAULT)
        with self.assertRaises(ValueError):
            backgrounds.save("theme", "invalid")

    def test_thread_budget_is_portable(self):
        self.assertEqual(rendering.rain_threads(), "auto")
        with patch("rendering.os.cpu_count", return_value=4):
            rendering.save_threads("3")
            self.assertEqual(rendering.rain_threads(), "3")
            with self.assertRaises(ValueError):
                rendering.save_threads("32")
        with patch("rendering.os.cpu_count", return_value=2):
            self.assertEqual(rendering.rain_threads(), "auto")


class Display(Preferences):
    @patch("display_modes.xrandr")
    def test_desktop_refresh_restores_size_after_timeout(self, randr):
        randr.side_effect = [subprocess.TimeoutExpired("xrandr", 3), ""]
        display.refresh_desktop()
        self.assertEqual([call.args for call in randr.call_args_list],
                         [("--fb", "1288x800"), ("--fb", "1280x800")])

    @patch.object(Path, "read_text", return_value="boot=live video=Virtual-1:1280x800M@120")
    @patch("display_modes.xrandr")
    @patch("rendering.configure_display")
    def test_use_the_live_console_timing_in_both_directions(self, auto, randr, cmdline):
        text = ("Virtual-1 connected primary 1064x800+0+0\n"
                "   1064x800  60.00*+\n   1280x800  60.00 119.97\n"
                "   1280x800_120 120.00\n   800x600 60.32\n")
        randr.return_value = text
        self.assertTrue(display.configure(True))
        randr.assert_called_with("--output", PORT, "--mode", "1280x800",
                                 "--rate", "119.97", "--pos", "0x0")
        auto.assert_not_called()
        active = text.replace("60.00*+", "60.00 +").replace("119.97", "119.97*")
        randr.return_value = active
        randr.reset_mock()
        with patch.object(Path, "exists", return_value=True), patch.object(subprocess, "run") as run:
            display.logout()
            randr.assert_called_once_with("--current", timeout=.4)
            run.assert_called_once_with(["loginctl", "terminate-session", "self"], check=True)
        for query in (text + SECOND, text.replace("119.97", "119.00"), text.replace(PORT, "eDP-1")):
            randr.return_value = query
            auto.reset_mock()
            display.configure(True)
            auto.assert_called_once_with(True)
        for flags in ("quiet", "boot=live video=Virtual-1:1280x800M@120 nomodeset"):
            cmdline.return_value = flags
            randr.reset_mock()
            display.configure(True)
            randr.assert_not_called()

    def test_logout_resets_only_single_virtio_without_saving(self):
        text = BEFORE.split("DP-1")[0] + "   800x600 60.32\n"
        with patch.object(Path, "exists", return_value=True), \
                patch.object(Path, "read_text", return_value="quiet"), \
                patch.object(display, "xrandr", return_value=text) as randr, \
                patch.object(display, "save") as save, patch.object(subprocess, "run") as run:
            display.logout()
            randr.assert_called_with("--output", PORT, "--mode", "800x600",
                                     "--rate", "60.32", "--pos", "0x0", timeout=.6)
            run.assert_called_once_with(["loginctl", "terminate-session", "self"], check=True)
            for query in (text + SECOND, text.replace(PORT, "eDP-1"), BEFORE):
                randr.reset_mock()
                randr.return_value = query
                display.logout()
                randr.assert_called_once_with("--current", timeout=.4)
            save.assert_not_called()

    def test_logout_survives_failed_query_and_restores_on_rejection(self):
        text = BEFORE.split("DP-1")[0] + "   1024x768 60.00\n"
        with patch.object(Path, "exists", return_value=True), \
                patch.object(Path, "read_text", return_value="quiet"), \
                patch.object(display, "xrandr", side_effect=[OSError(), text, ""]), \
                patch.object(display, "restore") as restore, patch.object(subprocess, "run") as run:
            display.logout()
            run.assert_called_once_with(["loginctl", "terminate-session", "self"], check=True)
            run.side_effect = subprocess.CalledProcessError(1, "loginctl")
            with self.assertRaises(subprocess.CalledProcessError):
                display.logout()
            restore.assert_called_once_with(display.displays(text))
        self.assertFalse(display.path().exists())

    @patch("display_modes.xrandr", return_value=BEFORE + SECOND)
    def test_no_generated_timings_for_physical_or_multiple_outputs(self, xrandr):
        for listing in (BEFORE + SECOND, BEFORE.replace("Virtual-1", "eDP-1")):
            xrandr.return_value = listing
            with self.assertRaises(ValueError):
                display.register(1024, 768, 120)
        self.assertEqual([args.args for args in xrandr.call_args_list], [("--query",)] * 2)
        for args in ((801, 600, 120), (800, 400, 120), (4096, 2160, 200), (800, 600, 400)):
            with self.assertRaises(ValueError):
                display.modeline(*args)

    @patch("display_modes.virtual_only", return_value=True)
    @patch("display_modes.xrandr", return_value=BEFORE.replace("1280x800_120", "1280x800_mt120"))
    @patch("display_modes.modeline", return_value=["1280x800_mt120"])
    def test_reuse_registered_mode(self, generate, xrandr, virtual):
        self.assertEqual(display.register(1280, 800, 120), ("1280x800_mt120", "120.00"))
        xrandr.assert_called_once_with("--query")

    @patch("display_modes.xrandr", return_value=BEFORE)
    def test_passive_listing_does_not_probe_hardware(self, xrandr):
        current = display.query(current=True)
        xrandr.assert_called_once_with("--current")
        self.assertEqual(display.query(), current)
        xrandr.assert_called_with("--query")

    def test_disabled_screens_and_virtual_rate(self):
        screens = display.displays(BEFORE + SECOND)
        self.assertEqual(list(screens), [PORT, "HDMI-1"])
        self.assertEqual(screens[PORT].current, ("1280x800_120", "120.00"))
        self.assertEqual(screens[PORT].preferred, ("1280x800", "74.99"))
        self.assertEqual(len(screens[PORT].modes), 4)
        self.assertEqual(screens["HDMI-1"].pos, "1280x0")
        self.assertNotIn(CHOICE, screens["HDMI-1"].modes)

    @patch("display_modes.xrandr")
    def test_only_a_confirmed_verified_change_is_saved(self, xrandr):
        xrandr.side_effect = [BEFORE + SECOND, "", AFTER + SECOND, AFTER + SECOND]
        self.assertEqual(display.trial(PORT, CHOICE, lambda: True), "kept")
        self.assertEqual(display.saved(), {PORT: CHOICE})
        self.assertEqual(xrandr.call_args_list[1].args,
                         ("--output", PORT, "--mode", "1920x1080", "--rate", "59.94", "--pos", "0x0"))
        self.assertNotIn(b"HDMI", display.path().read_bytes())

    @patch("display_modes.xrandr")
    def test_unadvertised_mode_or_rate_never_runs(self, xrandr):
        xrandr.return_value = BEFORE
        for choice in [("--off", "120.00"), ("1280x800", "120.00"), ("1920x1080", "500")]:
            self.assertEqual(display.trial(PORT, choice), "unavailable")
        self.assertTrue(all(c.args == ("--query",) for c in xrandr.call_args_list))

    @patch("display_modes.xrandr")
    def test_cancel_or_exit_restores_old_timing_and_keeps_prior_file(self, xrandr):
        display.save({PORT: ("1280x800", "74.99")})
        for error in (None, BrokenPipeError()):
            xrandr.reset_mock()
            xrandr.side_effect = [BEFORE, "", AFTER, AFTER, "", BEFORE]
            result = display.trial(PORT, CHOICE, MagicMock(return_value=False, side_effect=error))
            self.assertEqual(result, "failed" if error else "reverted")
            self.assertIn("1280x800_120", xrandr.call_args_list[-2].args)
            self.assertEqual(display.saved(), {PORT: ("1280x800", "74.99")})

    @patch("display_modes.xrandr")
    def test_read_back_failure_and_write_failure_never_confirm(self, xrandr):
        xrandr.side_effect = [BEFORE, "", AFTER, BEFORE, BEFORE, BEFORE]
        self.assertEqual(display.trial(PORT, CHOICE, lambda: True), "failed")
        xrandr.side_effect = [BEFORE, "", AFTER, AFTER, AFTER, "", BEFORE]
        with patch("display_modes.save", side_effect=OSError()):
            self.assertEqual(display.trial(PORT, CHOICE, lambda: True), "failed")
        self.assertFalse(display.path().exists())

    @patch("display_modes.xrandr")
    def test_command_timeout_still_attempts_restore(self, xrandr):
        xrandr.side_effect = [BEFORE, subprocess.TimeoutExpired("xrandr", 1), AFTER, "", BEFORE]
        self.assertEqual(display.trial(PORT, CHOICE), "failed")
        self.assertIn("120.00", xrandr.call_args_list[-2].args)

    @patch("rendering.configure_display")
    @patch("display_modes.xrandr")
    def test_login_validates_saved_mode_before_auto_selection(self, xrandr, auto):
        display.save({PORT: CHOICE})
        xrandr.side_effect = [BEFORE, "", AFTER]
        display.configure(True)
        auto.assert_not_called()
        xrandr.side_effect = [SECOND]
        display.configure(False)
        auto.assert_called_once_with(False)
        for data in (b"[]", b'{"Virtual-1":{"name":1}}', b"\xFF"):
            display.path().write_bytes(data)
            self.assertEqual(display.saved(), {})

    @patch("rendering.configure_display")
    @patch("display_modes.xrandr")
    def test_virtual_custom_timing_is_recreated_only_for_virtio(self, xrandr, auto):
        display.save({PORT: ("1280x800_120", "120.00")})
        boot = BEFORE.replace("   1280x800_120 120.00*", "").replace("74.99 +", "74.99*+")
        xrandr.side_effect = [boot]
        display.configure(False)
        auto.assert_called_once_with(False)
        self.assertEqual(xrandr.call_count, 1)
        xrandr.side_effect = [boot, "", "", BEFORE, "", BEFORE]
        display.configure(True)
        self.assertIn("--newmode", xrandr.call_args_list[2].args)
        self.assertEqual(auto.call_count, 1)


class Graphics(Preferences):
    def test_graphics_defaults_and_overrides(self):
        self.assertEqual(rendering.preferences(), rendering.Preferences())
        self.assertFalse(rendering.accelerated())
        os.environ["MESHTOR_ACCELERATED"] = "1"
        self.assertTrue(rendering.accelerated())
        rendering.save(rendering.Preferences(True, False, "1"))
        self.assertFalse(rendering.accelerated())
        self.assertTrue(rendering.retain_windows(True, True))
        self.assertFalse(rendering.software())
        rendering.save(rendering.Preferences(False, True, "0"))
        self.assertFalse(rendering.accelerated())
        self.assertTrue(rendering.software())
        self.assertFalse(rendering.retain_windows(False, False))
        os.environ["MESHTOR_WINDOW_BACKING"] = "1"
        self.assertTrue(rendering.retain_windows(False, False))
        rendering.path().write_bytes(b"11autoevil")
        self.assertEqual(rendering.preferences(), rendering.Preferences())
        os.environ["MESHTOR_SOFTWARE_RENDERING"] = "1"
        self.assertTrue(rendering.software())
        self.assertFalse(rendering.accelerated())

    @patch("live_pair.Path.is_socket", return_value=True)
    @patch("live_pair.subprocess.run")
    def test_qemu_playback_is_optional_and_never_requests_the_mic(self, run, socket):
        env = {"PULSE_SERVER": "unix:/tmp/sound"}
        self.assertIsNone(live_pair.audio_backend({"PULSE_SERVER": "tcp:somewhere"}))
        run.assert_not_called()
        run.return_value.returncode = 0
        backend = live_pair.audio_backend(env)
        self.assertIn("pa,id=speakers", backend)
        argv = live_pair.command("test.iso", 1, True, audio=backend, offline=True, virgl=True, memory_mib=1024)
        self.assertIn("hda-output,audiodev=speakers", argv)
        self.assertNotIn("duplex", " ".join(argv))
        self.assertNotIn("-netdev", argv)
        self.assertIn("virtio-vga-gl", argv)
        for error in (OSError(), subprocess.TimeoutExpired("qemu", 3)):
            run.side_effect = error
            self.assertIsNone(live_pair.audio_backend(env))
        self.assertNotIn("-audiodev", live_pair.command("test.iso", 1))


def node(n, name, kind=sound.OUTPUT):
    return {"id": n, "info": {"props": {"media.class": kind, "object.serial": n + 100,
                                         "node.name": name, "node.description": name.title()}}}


class Sound(unittest.TestCase):
    @patch("sound.command")
    def test_devices_select_real_defaults_and_skip_monitors(self, command):
        data = [node(2, "desk"), node(3, "auto_null"), node(4, "desk.monitor", sound.INPUT),
                node(5, "headset"), node(6, "mic", sound.INPUT),
                {"props": {"metadata.name": "default"}, "metadata": [
                    {"subject": 0, "key": "default.audio.sink", "value": {"name": "headset"}}]}]
        command.side_effect = [json.dumps(data), "Volume: 0.82 [MUTED]", "Volume: 0.30"]
        output = sound.read()
        self.assertEqual([d.title for d in output[sound.OUTPUT][0]], ["Headset", "Desk"])
        self.assertEqual(output[sound.OUTPUT][1], (82, True))
        self.assertEqual(output[sound.INPUT][1], (30, False))
        self.assertEqual(len(output[sound.INPUT][0]), 1)

    @patch("sound.command")
    def test_missing_device_or_recycled_id_is_safe(self, command):
        device = sound.Device("7", 83, "speaker", "Speaker", sound.OUTPUT)
        command.return_value = "[]"
        self.assertEqual(sound.read()[sound.OUTPUT], ([], None))
        command.return_value = json.dumps([node(7, "speaker")])
        with self.assertRaises(ValueError):
            sound.change(device, "mute", False)
        self.assertTrue(all(c.args == ("pw-dump",) for c in command.call_args_list))

    @patch("sound.command")
    def test_real_controls_use_node_id_and_playback_uses_serial(self, command):
        device = sound.Device("7", 107, "speaker", "Speaker", sound.OUTPUT)
        dump = json.dumps([node(7, "speaker")])
        for operation, value, args in [("default", None, ("set-default", "7")),
                                       ("volume", 26, ("set-volume", "7", "26%")),
                                       ("mute", True, ("set-mute", "7", "1"))]:
            command.side_effect = [dump, "", "Volume: 0.26"]
            sound.change(device, operation, value)
            command.assert_any_call("wpctl", *args)
        command.side_effect = [dump, "Volume: 0.26", "", "Volume: 0.26"]
        sound.change(device, "test")
        self.assertEqual(command.call_args_list[-2].args[:2], ("pw-play", "--target=107"))
        command.side_effect = [dump, "Volume: 0.26 [MUTED]"]
        with self.assertRaises(ValueError):
            sound.change(device, "test")
        command.side_effect = [dump]
        with self.assertRaises(ValueError):
            sound.change(device, "volume", 101)


if __name__ == "__main__":
    unittest.main()
