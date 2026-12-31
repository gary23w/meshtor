"""Provider fixtures and isolation tests. No credentials, network or delivery needed."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from email import policy
from email.parser import BytesParser
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import mail_client as mail


class Mail(unittest.TestCase):
    def setUp(self):
        self.http = Mock(headers={})

    def test_guerrilla_temporary_session_and_expiry(self):
        addr = "room@guerrillamailblock.com"
        self.http.request.side_effect = [
            {"email_addr": addr, "sid_token": "session-id"},
            {"email": addr, "list": [{"mail_id": 42, "mail_from": "sender@example.org",
                                      "mail_subject": "Q &amp; A"}]},
            {"mail_body": "<p>Hello<br>again</p><img src='https://example.org/track'>"},
        ]
        box = mail.Mailbox("Guerrilla Mail", transport=self.http).open()
        msg, = box.messages()
        self.assertEqual(msg.subject, "Q & A")
        self.assertEqual(box.read(msg), "Hello\nagain")
        self.http.request.assert_called_with("/ajax.php", {"f": "fetch_email", "lang": "en",
                                             "sid_token": "session-id", "email_id": "42"}, form=True)
        with self.assertRaises(mail.MailError):
            box.send(addr, "Hello", "test")
        with patch.object(mail.time, "monotonic", return_value=box.expires):
            with self.assertRaises(mail.MailError):
                box.messages()
        self.assertEqual(self.http.request.call_count, 3)
        box.close()
        self.assertFalse(box.sid)

    def test_guerrilla_rejects_changed_inbox(self):
        self.http.request.side_effect = [{"email_addr": "one@example.org", "sid_token": "session"},
                                         {"email": "two@example.org", "list": []}]
        box = mail.Mailbox("Guerrilla Mail", transport=self.http).open()
        with self.assertRaises(mail.MailError):
            box.messages()

    def test_temp_mail_io(self):
        self.http.request.side_effect = [
            {"email": "temporary@example.org", "ttl": 300},
            {"messages": [{"id": "message", "from": "user@example.org", "subject": "test"}]},
            {"body_text": "Hello", "body_html": "<b>Other</b>"}]
        box = mail.Mailbox("Temp-Mail.io", "key-for-test", transport=self.http).open()
        self.assertEqual(self.http.headers["X-API-Key"], "key-for-test")
        self.assertFalse(box.can_send)
        self.assertEqual(box.read(box.messages()[0]), "Hello")
        self.http.request.assert_called_with("/v1/messages/message")
        box.close()
        self.assertEqual(self.http.headers, {})

    def test_agentmail_folders_reader_and_send(self):
        items = {"messages": [
            {"message_id": "<one/1>", "from": "Robin <robin@example.org>", "subject": "Hi",
             "labels": ["received"]},
            {"message_id": "two", "from": "user@example.org", "to": ["robin@example.org"],
             "labels": ["sent"]}]}
        self.http.request.side_effect = [{"inbox_id": "user@example.org"}, items,
                                         {"html": "<style>hidden</style><p>Welcome</p>"},
                                         {"message_id": "<sent>"}, items]
        box = mail.Mailbox("AgentMail", "sample-key", transport=self.http).open()
        self.http.request.assert_called_once_with("/v0/inboxes", {})
        msg, = box.messages()
        self.assertEqual(box.read(msg), "Welcome")
        path = "/v0/inboxes/user%40example.org/messages"
        self.http.request.assert_called_with(path + "/%3Cone%2F1%3E")
        box.send(msg.recipient(), "Re: Hi", "Thanks")
        self.http.request.assert_called_with(path + "/send",
                                             {"to": ["robin@example.org"], "subject": "Re: Hi", "text": "Thanks"})
        sent, = box.messages(sent=True)
        self.assertTrue(sent.sent)
        self.assertEqual(sent.sender, "robin@example.org")
        self.assertNotIn("sample-key", str(self.http.request.call_args_list))

    def test_existing_inbox_does_not_allocate_another_one(self):
        self.http.request.return_value = {"inbox_id": "user@example.org"}
        mail.Mailbox("AgentMail", "sample-key", "user@example.org", self.http).open()
        self.http.request.assert_called_once_with("/v0/inboxes/user%40example.org")

    def test_gmail_mime(self):
        raw = urlsafe_b64encode(b"Subject: Hello\r\nContent-Type: text/plain\r\n\r\nHi").decode()
        self.http.request.side_effect = [
            {"emailAddress": "user@example.org"}, {"messages": [{"id": "1"}]},
            {"payload": {"headers": [{"name": "From", "value": "friend@example.org"},
                                     {"name": "Subject", "value": "Hello"}]}},
            {"raw": raw}, {"id": "2"}]
        box = mail.Mailbox("Gmail", "test-token", transport=self.http).open()
        self.assertEqual(self.http.headers["Authorization"], "Bearer test-token")
        msg, = box.messages()
        self.assertEqual(box.read(msg), "Hi")
        box.send(msg.recipient(), "Re: Hello", "Hello again")
        endpoint, data = self.http.request.call_args.args
        self.assertEqual(endpoint, "/gmail/v1/users/me/messages/send")
        mime = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(data["raw"]))
        self.assertEqual(mime["To"], "friend@example.org")
        self.assertEqual(mime["From"], box.email)
        self.assertEqual(mime.get_content().strip(), "Hello again")

    def test_reject_unusable_headers_and_ambiguous_send(self):
        box = mail.Mailbox("AgentMail", "sample-key", transport=self.http)
        self.http.request.side_effect = [{"inbox_id": "user@example.org"}, {}]
        box.open()
        for to, title in [("a@example.org,b@example.org", "News"),
                          ("friend@example.org", "Hello\r\nBcc: b@example.org")]:
            with self.assertRaises(mail.MailError):
                box.send(to, title, "test")
        with self.assertRaisesRegex(mail.MailError, "Check Sent"):
            box.send("a@example.org", "News", "test")
        self.assertEqual(self.http.request.call_count, 2)

    @patch.object(mail, "site_route")
    @patch.object(mail, "Indicator")
    def test_no_direct_fallback_or_silent_network_switch(self, indicator, route):
        service = mail.Service("AgentMail")
        indicator.return_value.gate.side_effect = [
            None, {"generation": "first", "web": False}, {"generation": "second", "web": True}]
        for _ in range(2):
            with self.assertRaisesRegex(mail.MailError, "Mail paused"):
                service.request("/v0/inboxes")
        conn = service.conn = Mock()
        owner = service.owner = Mock()
        service.generation = "first"
        with self.assertRaisesRegex(mail.MailError, "Internet changed"):
            service.request("/v0/inboxes")
        route.assert_not_called()
        conn.request.assert_not_called()
        conn.close.assert_called_once()
        owner.close.assert_called_once()

    @patch.object(mail, "Indicator")
    def test_redirects_cannot_forward_credentials(self, indicator):
        service = mail.Service("Gmail")
        service.headers["Authorization"] = "Bearer sample-token"
        indicator.return_value.gate.return_value = {"generation": "network", "web": True}
        conn = service.conn = Mock()
        response = Mock(status=302)
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        conn.getresponse.return_value = response
        with self.assertRaisesRegex(mail.MailError, "HTTP 302"):
            service.request("/profile")
        conn.request.assert_called_once()
        conn.close.assert_called_once()
