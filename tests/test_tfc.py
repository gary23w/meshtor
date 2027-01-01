"""TFC boot, portal and Mail regressions. No accounts or network access."""
from base64 import urlsafe_b64decode
from email import policy
from email.parser import BytesParser
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
from hub import Hub
import mail_client
import sealed_mail


class Policy(unittest.TestCase):
    def test_profile_cannot_reenable_web_or_reuse_saved_owners(self):
        for mode in ["global", "private"]:
            with patch("networks.available", return_value=True), patch("pages.load") as load:
                hub = Hub(mode, tfc=True)
            self.addCleanup(hub.close)
            load.assert_not_called()
            hub.record["web"] = True
            hub.zone = Mock()
            hub.zone.sock.recv.return_value = b"OK\n"
            hub.routes()
            self.assertTrue(hub.state()["tfc"])
            self.assertFalse(hub.state()["web"])
            self.assertFalse(hub.browser_gate()["web"])
            self.assertFalse(hub.indicator()["web"])
            self.assertTrue(hub.zone.sock.sendall.call_args.args[0].startswith(b"closed"))
            self.assertFalse(hub.storage)

    def test_existing_defaults(self):
        hub = Hub("global", "/nonexistent")
        self.addCleanup(hub.close)
        self.assertFalse(hub.state()["tfc"])
        self.assertTrue(hub.web())
        menu = (ROOT / "grub.cfg").read_text()
        self.assertIn("set default=0", menu)
        self.assertNotIn("meshtor.tfc", menu.split("submenu")[0])
        self.assertIn("meshtor.tfc meshtor.private", menu)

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
