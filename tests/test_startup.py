"""Live boot and panel contracts. Never change host users, groups or passwords."""
import contextlib
import io
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import appearance
import install
import layout
import start_panel


class LiveOwner(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", sys.path.copy()):
            self.setup = runpy.run_path(str(LIB / "owner"))["setup"]
        self.run_command = Mock()
        self.env = Mock()
        self.env.geteuid.return_value = 0
        self.env.ttyname.return_value = "/dev/tty1"
        self.cmdline = Mock()
        self.cmdline.read_text.return_value = "boot=live quiet"
        self.installed = Mock()
        self.installed.exists.return_value = False
        self.policy = Mock()
        self.login = bytearray(b"example only")
        self.password = Mock(return_value=self.login)
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(self.setup.__globals__, os=self.env, run=self.run_command,
                          password=self.password, Path={"/proc/cmdline": self.cmdline,
                          "/etc/meshtor-installed": self.installed,
                          "/etc/sudoers.d/meshtor": self.policy}.__getitem__))

    def test_no_default_login_and_no_passwordless_sudo(self):
        config = (ROOT / "configure.sh").read_text()
        self.assertNotIn("user:meshtor", config)
        self.assertIn("passwd -l user", config)
        self.assertIn("passwd -l root", config)
        unit = (ROOT / "rootfs/etc/systemd/system/meshtor-owner.service").read_text()
        for rule in ("Before=getty@tty1.service", "ConditionKernelCommandLine=boot=live",
                     "ConditionKernelCommandLine=!meshtor.install", "ConditionKernelCommandLine=!meshtor.test",
                     "ConditionPathExists=!/etc/meshtor-installed", "TTYPath=/dev/tty1", "LimitCORE=0"):
            self.assertIn(rule, unit)
        self.assertNotIn("meshtor.owner", (ROOT / "grub.cfg").read_text())

    def test_console_only_on_a_normal_live_boot(self):
        for flags in ("boot=live meshtor.install", "boot=live meshtor.test", "quiet"):
            self.cmdline.read_text.return_value = flags
            with self.assertRaises(SystemExit):
                self.setup()
        self.cmdline.read_text.return_value = "boot=live"
        for uid, tty, installed in ((1000, "/dev/tty1", False), (0, "/dev/pts/0", False),
                                    (0, "/dev/tty1", True)):
            self.env.geteuid.return_value = uid
            self.env.ttyname.return_value = tty
            self.installed.exists.return_value = installed
            with self.assertRaises(SystemExit):
                self.setup()
        self.password.assert_not_called()
        self.run_command.assert_not_called()
        self.assertEqual(self.output.getvalue(), "")

    def test_clear_boot_messages_before_password_entry(self):
        def prompt(*args):
            self.assertTrue(self.output.getvalue().startswith("\033[3J\033[2J\033[H"))
            self.assertIn("Live administrator", self.output.getvalue())
            return self.login

        self.password.side_effect = prompt
        self.setup()

    def test_password_and_policy_must_succeed_before_granting_sudo(self):
        self.password.side_effect = [install.Cancelled(), self.login]
        seen = []
        def run(*args, secret=None):
            if secret is not None:
                self.assertEqual(secret, b"user:example only\n")
                seen.append(secret)
        self.run_command.side_effect = run
        self.setup()
        self.assertEqual(self.password.call_count, 2)
        self.assertEqual(self.run_command.call_args_list, [call("chpasswd", secret=seen[0]),
                         call("visudo", "-cq"), call("usermod", "-aG", "sudo", "user")])
        self.assertFalse(any(self.login) or any(seen[0]))
        self.policy.write_text.assert_called_once_with("Defaults:user timestamp_timeout=0\n")
        self.policy.chmod.assert_called_once_with(0o440)

    def test_secrets_erased_and_group_unchanged_on_setup_error(self):
        for fail in ("chpasswd", "visudo"):
            self.run_command.reset_mock()
            self.login[:] = b"fixture login"
            def run(*args, **kwargs):
                if args[0] == fail:
                    raise install.InstallError("failure")
            self.run_command.side_effect = run
            with self.assertRaises(install.InstallError):
                self.setup()
            self.assertNotIn(call("usermod", "-aG", "sudo", "user"), self.run_command.call_args_list)
            self.assertFalse(any(self.login))
            self.assertFalse(any(self.run_command.call_args_list[0].kwargs["secret"]))


class LiveConsole(unittest.TestCase):
    def test_virtual_console_mode_on_live_graphics_entries(self):
        entries = [line.split() for line in (ROOT / "grub.cfg").read_text().splitlines()
                   if line.lstrip().startswith("linux /live/vmlinuz ")]
        self.assertTrue(entries)
        for flags in entries:
            with self.subTest(flags=flags):
                options = [flag for flag in flags if flag.startswith("video=")]
                if "nomodeset" in flags or "meshtor.install" in flags:
                    self.assertEqual(options, [])
                else:
                    self.assertEqual(options, ["video=Virtual-1:800x600@60"])

    def test_first_login_clears_and_logout_requires_sign_in(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cmdline, console = root / "cmdline", root / "tty1"
            login = (LIB / "live-login").read_text()
            for path, target in (("/etc/meshtor-installed", root / "installed"),
                                 ("/run/meshtor-first-login", root / "first"),
                                 ("/proc/cmdline", cmdline), ("/dev/tty1", console)):
                login = login.replace(path, str(target))
            login = login.replace("/sbin/agetty", "/bin/echo")

            def run():
                return subprocess.check_output(["/bin/sh", "-c", login, "live-login", "tty1"], text=True)

            cmdline.write_text("boot=live meshtor.login")
            self.assertEqual(run(), "tty1 linux\n")
            self.assertIn(b"\033[2J", console.read_bytes())
            cmdline.write_text("boot=live meshtor.private")
            self.assertEqual(run(), "--autologin user tty1 linux\n")
            console.write_bytes(b"old screen")
            self.assertEqual(run(), "tty1 linux\n")
            self.assertIn(b"\033[2J", console.read_bytes())

    def test_only_live_desktop_clears_and_redirects_the_console(self):
        profile = (ROOT / "rootfs/etc/profile.d/meshtor.sh").read_text()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            marker = root / "installed"
            profile = profile.replace("/etc/meshtor-installed", str(marker))
            for name, command in {
                "tty": 'echo "$TEST_TTY"',
                "id": 'if [ "$1" = -u ]; then echo 1000; else echo meshdesk; fi',
                "systemd-cat": 'echo "journal $*" >&2',
                "startx": 'echo "desktop $*" >&2',
            }.items():
                tool = root / name
                tool.write_text("#!/bin/sh\n" + command + "\n")
                tool.chmod(0o755)

            def run(tty, display=""):
                result = subprocess.run(["/bin/sh", "-c", profile], check=True, capture_output=True,
                                        text=True, env={"TEST_TTY": tty, "DISPLAY": display,
                                                        "PATH": f"{folder}:/usr/bin:/bin"})
                return result.stdout, result.stderr

            desktop = "/usr/local/bin/live-desktop -- :0 vt1 -nolisten tcp\n"
            self.assertEqual(run("/dev/tty2"), ("", ""))
            self.assertEqual(run("/dev/tty1", ":0"), ("", ""))
            journal = "journal -t meshtor-desktop --level-prefix=no -- startx " + desktop
            self.assertEqual(run("/dev/tty1"), ("\033[3J\033[2J\033[H", journal))
            marker.touch()
            self.assertEqual(run("/dev/tty1"), ("", "desktop " + desktop))


class StartPanel(unittest.TestCase):
    def test_geometry_tracks_the_bottom_left(self):
        for width, height in ((640, 480), (1280, 800), (1280, 960), (1920, 1080)):
            x, y, w, h = start_panel.geometry(width, height)
            self.assertEqual(x, 8)
            self.assertGreaterEqual(y, 8)
            self.assertLessEqual(x + w, width - 8)
            self.assertEqual(y + h + layout.PANEL_HEIGHT, height - 8)

    def test_logout_needs_distinct_presses_in_a_single_super_hold(self):
        taps = start_panel.DoubleTap()
        self.assertFalse(taps.event(True, 0xfffffff0))
        self.assertFalse(taps.event(False, 0xfffffff6))
        self.assertTrue(taps.event(True, 41))
        self.assertFalse(taps.event(False, 80))
        self.assertFalse(taps.event(True, 150))
        self.assertFalse(taps.event(True, 420))
        self.assertFalse(taps.event(False, 430))
        taps.release_super()
        self.assertFalse(taps.event(True, 480))
        self.assertFalse(taps.event(False, 530))
        self.assertFalse(taps.event(True, 1600))
        self.assertFalse(taps.event(False, 1690))
        self.assertTrue(taps.event(True, 1770))
        self.assertFalse(taps.event(True, 1880))

    def test_private_socket_accepts_only_toggle_and_logout(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp):
            glib, switch = Mock(), Mock()
            logout = Mock()
            with start_panel.listen(glib, switch, logout) as server:
                read = glib.io_add_watch.call_args.args[-1]
                with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
                    sender.sendto(b"toggle anything", start_panel.endpoint())
                read()
                switch.assert_not_called()
                with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
                    sender.sendto(b"logout now", start_panel.endpoint())
                read()
                logout.assert_not_called()
                start_panel.toggle(logout=True)
                read()
                logout.assert_called_once_with()
                switch.assert_not_called()
                for i in (1, 2):
                    start_panel.toggle()
                    read()
                    self.assertEqual(switch.call_count, i)
            Path(tmp).chmod(0o755)
            with self.assertRaises(PermissionError):
                start_panel.endpoint()

    def test_each_palette_is_private_and_matches_the_desk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "meshtor-desk.palette"
            for p in appearance.THEMES.values():
                appearance.publish_desk(Path(tmp), p)
                name, *colors = path.read_text().split(" ")
                self.assertEqual(name, p.variant)
                self.assertEqual(len(colors), 16)
                self.assertEqual(colors[0], p.bg[1:])
                self.assertEqual(colors[8:10], [p.accent[1:], p.secondary[1:]])
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
