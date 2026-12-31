"""Session-only mail over the current Internet's isolated MeshTor web routes."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from http.cookies import SimpleCookie
import json
import re
import socket
import ssl
import time
from urllib.parse import quote, urlencode, urlsplit

from destinations import site_route
from workbench import Indicator

LIMIT = 4 * 1024 * 1024
HOSTS = {
    "Guerrilla Mail": "api.guerrillamail.com",
    "Temp-Mail.io": "api.temp-mail.io",
    "AgentMail": "api.agentmail.to",
    "Gmail": "gmail.googleapis.com",
}


class MailError(Exception):
    """Only controlled messages from this module may reach the status line."""


def address(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[a-zA-Z0-9_+%.'!-]{1,64}@[a-zA-Z0-9.-]{1,185}\.[a-zA-Z]{2,63}", value):
        raise MailError("Enter one complete email address.")
    return value


def segment(value):
    if not isinstance(value, str) or not value or len(value) > 998 or value in (".", ".."):
        raise MailError("The provider returned an invalid message ID.")
    return quote(value, safe="")


class Route(HTTPSConnection):
    """A route can reconnect only to its assigned origin through the local SOCKS listener."""

    def __init__(self, host, port):
        super().__init__(host, timeout=30, context=ssl.create_default_context())
        self.proxy_port = port

    def connect(self):
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            raw.settimeout(self.timeout)
            raw.connect(("127.0.0.1", self.proxy_port))
            raw.sendall(b"\x05\x01\x00")
            if raw.recv(2, socket.MSG_WAITALL) != b"\x05\x00":
                raise ConnectionError()
            name = self.host.encode("ascii")
            raw.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + b"\x01\xbb")
            if raw.recv(10, socket.MSG_WAITALL) != b"\x05\x00\x00\x01" + bytes(6):
                raise ConnectionError()
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class Service:
    """Hold a single origin lease for the mailbox. An Internet switch requires reopening it."""

    def __init__(self, name):
        self.name = name
        self.host = HOSTS[name]
        self.indicator = Indicator()
        self.generation = self.owner = self.conn = None
        self.headers = {"Accept": "application/json", "User-Agent": "MeshTor Mail/1"}

    def close(self):
        if self.conn:
            self.conn.close()
            self.conn = None
        if self.owner:
            self.owner.close()
            self.owner = None

    def check(self):
        gate = self.indicator.gate()
        if not gate or not gate["web"]:
            self.close()
            raise MailError("Mail paused. Connect to an Internet with Tor web access.")
        if self.generation and self.generation != gate["generation"]:
            self.close()
            raise MailError("Internet changed. Reopen Mail to connect on this network.")
        self.generation = gate["generation"]
        if not self.conn:
            self.owner, proxy = site_route(self.generation, self.host, False)
            self.conn = Route(self.host, urlsplit(proxy).port)

    def request(self, path, data=None, *, form=False):
        try:
            self.check()
            body = None
            headers = self.headers.copy()
            if data is not None:
                body = urlencode(data).encode() if form else json.dumps(data).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
            self.conn.request("POST" if body is not None else "GET", path, body, headers)
            with self.conn.getresponse() as response:
                if response.status in (401, 403):
                    raise MailError("Access denied. Check your key, its permissions, or the provider’s Tor policy.")
                if response.status == 429:
                    raise MailError("Provider rate limit reached. Wait a few minutes before refreshing.")
                if response.status == 404:
                    raise MailError("Mailbox or message unavailable. It may have expired.")
                if response.status in (409, 422):
                    raise MailError("The provider declined that address or message. Check the details.")
                if not 200 <= response.status < 300:
                    raise MailError(f"Mail provider returned HTTP {response.status}.")
                if self.name == "Guerrilla Mail" and not self.headers.get("Cookie"):
                    cookie = SimpleCookie()
                    for field in response.headers.get_all("Set-Cookie", []):
                        cookie.load(field)
                    if "PHPSESSID" in cookie:
                        self.headers["Cookie"] = cookie["PHPSESSID"].OutputString(attrs=[])
                payload = response.read(LIMIT + 1)
                if len(payload) > LIMIT:
                    raise MailError("This message exceeds the 4 MiB response limit.")
                result = json.loads(payload)
                if not isinstance(result, dict) or result.get("error"):
                    raise MailError("The provider could not complete this request.")
                return result
        except (HTTPException, OSError, ValueError, MailError, RecursionError) as exc:
            self.close()
            if isinstance(exc, MailError):
                raise
            raise MailError("Could not complete the request over Tor. Check the connection or provider.") from None


class PlainText(HTMLParser):
    """Extract text without opening links, images, attachments or a browser."""
    def __init__(self):
        super().__init__()
        self.lines = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            self.link = href[:2048] if href.startswith("https://") else ""
        if tag in ("style", "script"):
            self.skip = True
        if tag in ("p", "br", "li", "div", "tr"):
            self.lines.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip = False
        if tag == "a":
            href = getattr(self, "link", "")
            if href:
                self.lines.append(" (" + href + ")")
                self.link = ""

    def handle_data(self, data):
        if not self.skip:
            self.lines.append(data)


def plain(text, html=None):
    if isinstance(html, list):
        html = "\n".join(html)
    if not text and html:
        parser = PlainText()
        parser.feed(html)
        parser.close()
        text = re.sub(r"\n\s*\n+", "\n\n", "".join(parser.lines)).strip()
    return (text or "No readable text in this message.").replace("\x00", "")[:300000]


def line(text):
    # Don't let message fields spoof multiple rows or reorder an address.
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", str(text or ""))[:512]


@dataclass(frozen=True)
class Message:
    key: str
    sender: str
    subject: str
    date: str
    sent: bool = False

    def recipient(self):
        return address(parseaddr(self.sender)[1])


def summary(key, sender, subject, date="", sent=False):
    return Message(segment(key), line(sender), line(subject) or "(No subject)", line(date), sent)


class Mailbox:
    def __init__(self, provider, key="", existing="", transport=None):
        self.provider = provider
        self.service = transport or Service(provider)
        self.can_send = provider in ("AgentMail", "Gmail")
        self.expires = None
        self.cache = {}
        self.email = ""
        self.base = ""
        self.sid = ""
        if provider in ("AgentMail", "Gmail", "Temp-Mail.io"):
            key = key.strip()
            if not re.fullmatch(r"[!-~]{8,4096}", key):
                raise MailError("Enter the provider’s API key or access token.")
            if provider == "Temp-Mail.io":
                self.service.headers["X-API-Key"] = key
            else:
                self.service.headers["Authorization"] = "Bearer " + key
        self.existing = existing.strip()

    def close(self):
        self.service.close()
        self.service.headers.clear()
        self.cache.clear()
        self.sid = ""

    def guerrilla(self, action, **args):
        fields = dict(f=action, lang="en", **args)
        if self.sid:
            fields["sid_token"] = self.sid
        return self.service.request("/ajax.php", fields, form=True)

    def open(self):
        request = self.service.request
        if self.provider == "Guerrilla Mail":
            item = self.guerrilla("get_email_address")
            self.email = address(item["email_addr"])
            self.sid = item.get("sid_token", "")
            if not self.sid and not self.service.headers.get("Cookie"):
                raise MailError("Missing mailbox session. Try a new address.")
            self.expires = time.monotonic() + 3600
        elif self.provider == "Temp-Mail.io":
            item = request("/v1/emails", {})
            self.email = address(item["email"])
            self.expires = time.monotonic() + int(item["ttl"])
        elif self.provider == "AgentMail":
            path = "/v0/inboxes"
            item = (request(path + "/" + segment(address(self.existing))) if self.existing
                    else request(path, {}))
            self.email = address(item.get("email") or item["inbox_id"])
            self.base = path + "/" + segment(item["inbox_id"]) + "/messages"
        elif self.provider == "Gmail":
            self.base = "/gmail/v1/users/me/messages"
            self.email = address(request("/gmail/v1/users/me/profile")["emailAddress"])
        return self

    def check_expiry(self):
        if self.expires and time.monotonic() >= self.expires:
            raise MailError("This temporary inbox has expired. Create a new one.")

    def messages(self, sent=False):
        self.check_expiry()
        request = self.service.request
        if self.provider == "Guerrilla Mail":
            item = self.guerrilla("get_email_list", offset=0)
            if item.get("email", self.email) != self.email:
                raise MailError("This temporary session ended. Create a new inbox.")
            return [summary(str(m["mail_id"]), unescape(m["mail_from"]), unescape(m["mail_subject"]),
                            m.get("mail_date")) for m in item["list"]]
        if self.provider == "Temp-Mail.io":
            items = request("/v1/emails/" + segment(self.email) + "/messages")["messages"]
            return [summary(m["id"], m["from"], m.get("subject"), m.get("created_at")) for m in items]
        if self.provider == "AgentMail":
            items = request(self.base + "?limit=50")["messages"]
            return [summary(m["message_id"], ", ".join(m["to"]) if sent else m["from"],
                            m.get("subject"), m.get("timestamp"), sent) for m in items
                    if ("sent" in m.get("labels", []) or
                        parseaddr(m.get("from", ""))[1].casefold() == self.email.casefold()) == sent]
        folder = "SENT" if sent else "INBOX"
        items = request(self.base + "?maxResults=12&labelIds=" + folder).get("messages", [])
        result = []
        for m in items[:12]:
            ident = m["id"]
            cache_key = (ident, sent)
            if cache_key not in self.cache:
                path = self.base + "/" + segment(ident)
                item = request(path + "?format=metadata&metadataHeaders=From&metadataHeaders=To"
                               "&metadataHeaders=Subject&metadataHeaders=Date")
                h = {v["name"].lower(): v["value"] for v in item["payload"]["headers"]}
                self.cache[cache_key] = summary(ident, h.get("to" if sent else "from"),
                                                h.get("subject"), h.get("date"), sent)
            result.append(self.cache[cache_key])
        if len(self.cache) > 96:
            self.cache.clear()
        return result

    def read(self, message):
        self.check_expiry()
        request = self.service.request
        if self.provider == "Guerrilla Mail":
            item = self.guerrilla("fetch_email", email_id=message.key)
            return plain(None, item["mail_body"])
        if self.provider == "Temp-Mail.io":
            item = request("/v1/messages/" + message.key)
            return plain(item.get("body_text"), item.get("body_html"))
        path = self.base + "/" + message.key
        if self.provider == "AgentMail":
            item = request(path)
            return plain(item.get("text"), item.get("html"))
        raw = request(path + "?format=raw")["raw"]
        mime = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(raw + "==="))
        part = mime.get_body(preferencelist=("plain", "html"))
        if not part:
            return plain(None)
        text = part.get_content()
        return plain(None, text) if part.get_content_subtype() == "html" else plain(text)

    def validate(self, to, subject, body):
        if not self.can_send:
            raise MailError("This address only receives email.")
        to = address(to.strip())
        if not subject.strip() or len(subject) > 250 or line(subject) != subject:
            raise MailError("Enter a single subject line up to 250 characters.")
        if not body.strip() or len(body.encode()) > 128 * 1024:
            raise MailError("Enter a message of up to 128 KiB.")
        return to, subject, body

    def send(self, to, subject, body):
        to, subject, body = self.validate(to, subject, body)
        if self.provider == "AgentMail":
            payload = {"to": [to], "subject": subject, "text": body}
        else:
            message = EmailMessage()
            message["From"], message["To"], message["Subject"] = self.email, to, subject
            message.set_content(body)
            payload = {"raw": urlsafe_b64encode(message.as_bytes(policy=policy.SMTP)).decode()}
        result = self.service.request(self.base + "/send", payload)
        if not result.get("id" if self.provider == "Gmail" else "message_id"):
            raise MailError("No send confirmation. Check Sent before trying again.")
