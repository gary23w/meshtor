"""Exercise the Mail service chooser without accounts or network access."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"


@unittest.skipUnless(os.getenv("MESHTOR_TEST_DISPLAY") and
                     os.getenv("MESHTOR_TEST_DISPLAY") == os.getenv("DISPLAY"),
                     "Use a private display for GTK checks")
class MailSetup(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        sys.path.insert(0, str(LIB))
        import mail_app
        self.ui = mail_app
        self.enterContext(patch.object(mail_app.Gtk, "main_quit"))
        with patch.object(mail_app.Gtk.Window, "set_icon_from_file"):
            self.app = mail_app.Mail()
        self.addCleanup(mail_app.Gtk.StyleContext.remove_provider_for_screen,
                        self.app.window.get_screen(), self.app.style)
        self.addCleanup(self.app.window.destroy)

    def test_service_links(self):
        labels = ["Guerrilla Mail", "Temp-Mail.io setup", "AgentMail setup", "Gmail setup", "Proton Mail setup"]
        self.assertEqual(len(self.app.choices), len(labels))
        for choice, provider, expected in zip(self.app.choices, self.ui.PROVIDERS, labels):
            with self.subTest(service=provider[0]):
                choice.clicked()
                link, = [w for w in self.app.fields.get_children() if isinstance(w, self.ui.Gtk.LinkButton)]
                self.assertEqual(link.get_label(), expected)
                self.assertEqual(link.get_uri(), provider[-1])

    def test_proton_opens_web_without_creating_a_mailbox(self):
        sites = json.loads((LIB / "browser/sites.json").read_text(encoding="utf-8"))
        url, = [site["url"] for site in sites if site["name"] == "Proton Mail"]
        with patch.object(self.ui, "Mailbox") as mailbox, patch.object(self.ui.subprocess, "Popen") as launch:
            self.app.choices[-1].clicked()
            fields = self.app.fields.get_children()
            self.assertFalse(any(isinstance(w, self.ui.Gtk.Entry) for w in fields))
            go, = [w for w in fields if w.get_name() == "primary"]
            self.assertEqual(go.get_label(), "Open Proton Mail")
            launch.assert_not_called()
            go.clicked()
            launch.assert_called_once_with(["/usr/local/bin/web", url], start_new_session=True)
            launch.side_effect = OSError
            go.clicked()
            self.assertEqual(self.app.status.get_name(), "error")
            mailbox.assert_not_called()
            self.assertFalse(self.app.accounts)
