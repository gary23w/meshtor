"""TFC boot, portal and Mail regressions. No accounts or network access."""
from base64 import urlsafe_b64decode
from email import policy
from email.parser import BytesParser
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
from hub import Hub
import mail_client
import sealed_mail


class Policy(unittest.TestCase):
    def test_ordinary_modes_keep_profiles_and_honor_web_policy(self):
        for mode, route in [("global", b"global@"), ("private", b"web@"), ("offline", b"closed")]:
            with patch("networks.available", return_value=True), patch("pages.load", return_value={}) as load:
                hub = Hub(mode)
            self.addCleanup(hub.close)
            load.assert_called_once_with(mode == "offline")
            self.assertTrue(hub.storage)
            hub.zone = Mock()
            hub.zone.sock.recv.return_value = b"OK\n"
            for enabled in [True, False, True]:
                hub.record["web"] = enabled
                hub.routes()
                allowed = enabled and mode != "offline"
                self.assertEqual(hub.browser_gate()["web"], allowed)
                self.assertEqual(hub.indicator()["web"], allowed)
                self.assertTrue(hub.zone.sock.sendall.call_args.args[0].startswith(route if allowed else b"closed"))
            self.assertEqual(hub.state()["board"] is not None, mode == "global")

    def test_one_ordinary_mesh_and_separate_offline_roles(self):
        hub = Hub("global", "/nonexistent")
        self.addCleanup(hub.close)
        self.assertTrue(hub.web())
        self.assertNotIn("tfc", hub.state())
        menu = (ROOT / "grub.cfg").read_text()
        self.assertIn("set default=0", menu)
        self.assertNotIn("meshtor.tfc", menu)
        self.assertIn("meshtor.source", menu)
        self.assertIn("meshtor.destination", menu)
        live = (ROOT / "src/live.rs").read_text()
        self.assertIn('"official-v1"', live)
        self.assertNotIn("official-tfc", live)
        self.assertNotIn("MT_TFC", live)
        social = (ROOT / "src/social.rs").read_text()
        for room in ["Internet", "private group"]:
            self.assertIn(f"MeshTor {room} rendezvous v1", social)
            self.assertNotIn(f"TFC {room} rendezvous", social)

    def test_offline_roles_exclude_network_services(self):
        for name in ("meshtor.service", "mesh-tools.service", "mesh-pages.service",
                     "NetworkManager.service.d/guard.conf"):
            unit = (ROOT / "rootfs/etc/systemd/system" / name).read_text()
            for role in ("source", "destination"):
                self.assertIn("ConditionKernelCommandLine=!meshtor." + role, unit)
        rules = (ROOT / "rootfs/etc/nftables-isolated.conf").read_text()
        self.assertEqual(rules.count("policy drop;"), 3)
        self.assertEqual([x.strip() for x in rules.splitlines() if "accept" in x],
                         ['iifname "lo" accept', 'oifname "lo" accept'])
        guard = (LIB / "firewall").read_text()
        self.assertLess(guard.index("nftables-isolated"), guard.index("nftables-offline"))


@unittest.skipUnless(os.environ.get("MESHTOR_TEST_DISPLAY") and
                     os.environ.get("MESHTOR_TEST_DISPLAY") == os.environ.get("DISPLAY"),
                     "Use a disposable MeshTor test display")
class PeerSpeed(unittest.TestCase):
    def test_opening_privacy_or_declining_cannot_speed_up_a_link(self):
        import desktop
        page = desktop.column()
        self.addCleanup(page.destroy)
        ui = SimpleNamespace(content=page, message=Mock(return_value=False),
                             later=lambda request, ready: ready(request()))
        with (patch.object(desktop, "LINK_OWNER", True), patch.object(desktop, "socket") as local,
              patch.object(desktop.GLib, "timeout_add_seconds") as timer):
            control = local.socket.return_value.__enter__.return_value
            control.makefile.return_value.__enter__.return_value.readline.side_effect = [
                b"0 0 0 0 1\n", b"1 0 0 0 1\n", b"60 0\n", b"1 60 0 0 1\n",
                b"1 53 1 1 1\n", b"0 0\n", b"1 0 0 1 1\n", b"0 0 0 1 1\n", b"ERROR\n"]
            desktop.Desktop.speed_controls(ui)
            line, status, _, _, actions = page.get_children()
            toggle = line.get_children()[1]
            start, stop = actions.get_children()
            self.assertIn("Standard", status.get_text())
            self.assertFalse(actions.get_sensitive())
            toggle.set_active(True)
            self.assertFalse(toggle.get_active())
            control.sendall.assert_called_once_with(b"MODE\n")
            ui.message.return_value = True
            toggle.set_active(True)
            self.assertTrue(toggle.get_active())
            control.sendall.assert_called_with(b"TFC1\n")
            self.assertTrue(actions.get_sensitive())
            self.assertFalse(stop.get_sensitive())
            ui.message.return_value = False
            start.clicked()
            self.assertEqual(control.sendall.call_count, 2)
            self.assertIn("60 MB", ui.message.call_args.args[1])
            ui.message.return_value = True
            start.clicked()
            self.assertEqual(control.sendall.call_args_list[-2].args, (b"FAST\n",))
            self.assertFalse(start.get_sensitive())
            self.assertTrue(stop.get_sensitive())
            refresh = timer.call_args.args[1]
            self.assertTrue(refresh())
            self.assertIn("53s", status.get_text())
            stop.clicked()
            self.assertEqual(control.sendall.call_args_list[-2].args, (b"SLOW\n",))
            self.assertTrue(start.get_sensitive())
            self.assertFalse(stop.get_sensitive())
            ui.message.return_value = False
            toggle.set_active(False)
            self.assertTrue(toggle.get_active())
            ui.message.return_value = True
            toggle.set_active(False)
            control.sendall.assert_called_with(b"TFC0\n")
            self.assertFalse(toggle.get_active())
            self.assertIn("Standard", status.get_text())
            self.assertTrue(refresh())
            self.assertFalse(toggle.get_sensitive())
            self.assertIn("unavailable", status.get_text())
            ui.content = None
            self.assertFalse(refresh())

    def test_secondary_account_sees_mode_without_write_controls(self):
        import desktop
        page = desktop.column()
        self.addCleanup(page.destroy)
        ui = SimpleNamespace(content=page, message=Mock(), later=lambda job, ready: ready(job()))
        with (patch.object(desktop, "LINK_OWNER", False), patch.object(desktop, "socket") as local,
              patch.object(desktop.GLib, "timeout_add_seconds")):
            control = local.socket.return_value.__enter__.return_value
            control.makefile.return_value.__enter__.return_value.readline.return_value = b"1 0 0 1 2\n"
            desktop.Desktop.speed_controls(ui)
            line, status, _, _, actions = page.get_children()
            self.assertFalse(line.get_children()[1].get_sensitive())
            self.assertFalse(actions.get_sensitive())
            self.assertIn("1 of 2", status.get_text())
            control.sendall.assert_called_once_with(b"MODE\n")


class SealedMail(unittest.TestCase):
    def test_provider_roundtrip_without_a_key(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "packet"
            packet = sealed_mail.HEADER + bytes(sealed_mail.BLOCK - 8)
            path.write_bytes(packet)
            text = sealed_mail.load(path)
            service = Mock(headers={})
            service.request.side_effect = [{"emailAddress": "x@example.org"}, {"id": "ok"}]
            box = mail_client.Mailbox("Gmail", "test-token", transport=service).open()
            box.send("y@example.org", "Delivery", text)
            raw = urlsafe_b64decode(service.request.call_args.args[1]["raw"])
            mime = BytesParser(policy=policy.default).parsebytes(raw)
            data = sealed_mail.unpack(mail_client.plain(mime.get_content()))
            self.assertEqual(data, packet)
            target = path.with_name("saved")
            sealed_mail.save(target, data)
            self.assertEqual(target.read_bytes(), packet)
            with self.assertRaises(FileExistsError):
                sealed_mail.save(target, data)
            for bad in (text[:-1], text + "notes", "notes" + text, text.replace("\n", "\n!", 1)):
                self.assertIsNone(sealed_mail.unpack(bad))
            for data in (b"text", b"MTK1" + bytes(sealed_mail.BLOCK - 4), packet * 2):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    sealed_mail.load(path)


@unittest.skipUnless(os.environ.get("MESHTOR_TEST_DISPLAY") and
                     os.environ.get("MESHTOR_TEST_DISPLAY") == os.environ.get("DISPLAY"),
                     "Use a disposable desktop for Mail controls")
class MailControls(unittest.TestCase):
    def test_packet_composer_never_replaces_text_or_sends_the_preview(self):
        import mail_app
        gtk = mail_app.Gtk
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(Path, "home", return_value=folder))
        self.enterContext(patch.object(gtk.Window, "set_icon_from_file"))
        src, dst = folder / "in.mtp", folder / "out.mtp"
        packet = sealed_mail.HEADER + bytes(sealed_mail.BLOCK - 8)
        src.write_bytes(packet)
        app = mail_app.Mail()
        app.active = Mock(email="user@example.invalid", can_send=True)
        app.compose()
        app.run = lambda message, task, done, **opts: task()

        def choose(path, action):
            with (patch.object(gtk.FileChooserDialog, "run", return_value=gtk.ResponseType.OK),
                  patch.object(gtk.FileChooserDialog, "get_filename", return_value=str(path))):
                action()

        buf = app.body.get_buffer()
        buf.set_text("keep this")
        choose(src, app.packet_button.clicked)
        self.assertEqual(buf.get_text(*buf.get_bounds(), False), "keep this")
        buf.set_text("")
        choose(src, app.packet_button.clicked)
        self.assertFalse(app.body.get_editable())
        self.assertNotIn(sealed_mail.BEGIN, buf.get_text(*buf.get_bounds(), False))
        self.assertEqual(sealed_mail.unpack(app.packet_draft), packet)
        self.assertFalse(app.active.send.called)
        buf.insert_at_cursor("tamper")
        app.send()
        self.assertFalse(app.active.send.called)
        app.packet_button.clicked()
        self.assertTrue(app.body.get_editable())
        self.assertEqual(buf.get_char_count(), 0)
        choose(src, app.packet_button.clicked)
        app.send()
        app.active.send.assert_called_once_with("", "", sealed_mail.load(src))
        app.listing, app.reader, app.items = mail_app.box(), mail_app.box(), []
        app.active.read.return_value = sealed_mail.load(src)
        app.run = lambda message, task, done: done(task())
        app.read(SimpleNamespace(subject="Test", sent=False, sender="user@example.invalid", date=""))
        self.assertFalse(dst.exists())
        choose(dst, lambda: next(child for child in app.reader.get_children()
                     if isinstance(child, gtk.Button) and child.get_label() == "Save packet…").clicked())
        self.assertEqual(dst.read_bytes(), packet)
        mail_app.GLib.source_remove(app.timer)
        app.window.hide()
