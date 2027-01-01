"""Check the web launcher policy offline, without starting GTK or Tor."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
from destinations import address, HOME, portal_address, site_key, site_policy, site_route, viewport


class Web(unittest.TestCase):
    def test_public_news_and_embedded_publisher_stylesheet(self):
        items = json.loads((LIB / "browser/sites.json").read_text())
        news = next(i for i in items if i["name"] == "Hacker News")
        self.assertEqual((news["category"], news["url"]), ("News", "https://news.ycombinator.com/"))
        onion = site_key(next(i["url"] for i in items if i["name"] == "Ahmia"))
        for origin in (onion, ("https", "ahmia.fi")):
            for scripts in (False, True):
                policy = site_policy(scripts, origin=origin)
                parts = [part.strip() for part in policy.split(";")]
                self.assertTrue(any(s.startswith("style-src-elem ") and s.endswith(" data:") for s in parts))
                self.assertEqual([s for s in parts if not s.startswith("style-src-elem ")],
                                 [s.strip() for s in site_policy(scripts).split(";")])
            self.assertEqual(site_policy(False, True, origin=origin), site_policy(False, True))
        for other in (("http", "ahmia.fi"), ("https", "ahmia.fi.example.org"),
                      ("http", "x." + onion[1])):
            self.assertEqual(site_policy(True, origin=other), site_policy(True))

    def test_entire_local_library(self):
        for item in json.loads((LIB / "browser/sites.json").read_text()):
            with self.subTest(site=item["name"]):
                self.assertEqual(address(item["url"]), item["url"])
        name = "duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion"
        self.assertEqual(address(name, typed=True), "http://" + name)
        self.assertEqual(address("https://" + name), "https://" + name)

    def test_only_local_page_and_fragments_have_a_bridge(self):
        for fragment in ("", "#library", "#directory"):
            self.assertTrue(portal_address(HOME + fragment))
        for uri in (None, HOME + "api", HOME + "?a=1", "https://example.com/#" + HOME,
                    "http://127.0.0.1:9173@example.org/", "http://localhost:9173/"):
            self.assertFalse(portal_address(uri))

    def test_only_explicit_standard_ports_start_streams(self):
        generation = "1" * 24
        with patch("destinations.socket.socket") as create:
            for port in [80, 8080, 443.0, "443", True]:
                with self.assertRaises(ValueError):
                    site_route(generation, "example.org", True, port)
            create.assert_not_called()
            sock = create.return_value
            sock.recv.side_effect = [bytes([b]) for b in b"32123\n"]
            site_route(generation, "example.org", True, 443)
            sock.sendall.assert_called_once_with(b"WEBX\n" + generation.encode() + b" scripts example.org 443\n")

    def test_confirm_only_retries_public_https(self):
        generation = "a" * 24
        with patch("destinations.socket.socket") as create:
            onion = "duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion"
            for host, port in (("example.org", None), (onion, 443), (onion, 80)):
                with self.assertRaises(ValueError):
                    site_route(generation, host, False, port, confirm=True)
            create.assert_not_called()
            sock = create.return_value
            sock.recv.side_effect = [bytes([b]) for b in b"32123\n"]
            site_route(generation, "example.org", False, 443, confirm=True)
            sock.sendall.assert_called_once_with(b"WEBX\n" + generation.encode() + b" strict example.org 443 confirm\n")

    def test_addresses(self):
        self.assertEqual(address("Example.org/x", typed=True), "https://Example.org/x")
        self.assertEqual(address("https://example.org:443/"), "https://example.org:443/")
        for uri in [HOME, "http://example.org", "https://localhost", "https://example.org:22",
                    "data:text/html,x", "file:///etc/issue", "javascript:void(0)", "https://127.0.0.1",
                    "https://[::1]", "https://test.mesh/", "https://127.1", "https://foo.lan",
                    "https://good.org@bad.org", "https://bad.org\\@example.org", "mailto:me@example.com",
                    "http://wrong.onion", "https://" + "a"*56 + ".onion", "ordinary search words",
                    "https://example.org\nHost:x", "https://example.org..", "https://user:pass@example.org"]:
            for typed in (False, True):
                with self.subTest(url=uri, typed=typed), self.assertRaises(ValueError):
                    address(uri, typed=typed)

    def test_exact_site_boundaries(self):
        key = site_key("https://examPle.org:443/path?q=1")
        self.assertEqual(key, site_key("https://example.org/another"))
        self.assertNotEqual(key, site_key("https://www.example.org"))
        name = "duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion"
        self.assertNotEqual(site_key("http://" + name), site_key("https://" + name))

    def test_letterboxing(self):
        self.assertEqual(viewport(1280, 725), (1200, 700))
        self.assertEqual(viewport(800, 600), (800, 600))
        self.assertEqual(viewport(177, 84), (177, 84))
        for size in (400, 479, 599):
            self.assertEqual(viewport(size, 507), (400, 500))

    def test_csp_blocks_active_content(self):
        for scripts in (False, True):
            policy = site_policy(scripts)
            for kind in ("worker", "object", "font", "default"):
                self.assertIn(kind + "-src 'none'", policy)
            self.assertIn("form-action 'self'", policy)
            self.assertNotIn("unsafe-eval", policy)
        self.assertIn("frame-src 'none'", site_policy(False))
        self.assertIn("frame-src 'none'", site_policy(True))
        self.assertIn("frame-src https://challenges.cloudflare.com about:;", site_policy(True, third_party=True))
        self.assertIn("script-src 'none'", site_policy(False))
        self.assertIn("connect-src 'none'", site_policy(False))
        self.assertNotIn("https:", site_policy(False))
        self.assertNotIn("https:", site_policy(True))
        self.assertIn("script-src 'self' https:", site_policy(True, third_party=True))

    def test_text_only_rejects_site_assets_and_forms(self):
        with self.assertRaises(ValueError):
            site_policy(True, True)
        rules = site_policy(False, True).split("; ")
        for feature in ("style-src", "form-action", "script-src", "frame-src",
                        "img-src", "connect-src", "font-src", "worker-src", "media-src"):
            self.assertIn(feature + " 'none'", rules)

    def test_private_proxy_only(self):
        session = "a"*24
        with patch("destinations.socket.socket") as create:
            sock = create.return_value
            sock.recv.side_effect = list(b.to_bytes(1, "big") for b in b"32123\n")
            self.assertEqual(site_route(session, "example.org", False),
                             (sock, "socks5://127.0.0.1:32123"))
            sock.connect.assert_called_once_with("/run/meshtor/control")
            sock.sendall.assert_called_once_with(b"WEBX\n"+session.encode()+b" strict example.org\n")
            sock.close.assert_not_called()

    def test_route_failure_is_closed(self):
        for line in (b"", b"80\n", b"70000\n", b"9100", b"9xxx\n", b"00010\n", b"127.0.0.1\n"):
            with self.subTest(line=line), patch("destinations.socket.socket") as create:
                sock = create.return_value
                sock.recv.side_effect = [bytes([v]) for v in line] + [b""]
                with self.assertRaises(ConnectionError):
                    site_route("b"*24, "example.org", True)
                sock.close.assert_called_once()
        for generation, host in (("b"*24, "example.org\n"), ("other", "example.org"),
                                 ("b"*24, "example.org:443"), ("b"*24, "127.0.0.1")):
            with self.assertRaises(ValueError):
                site_route(generation, host, False)

    def test_default_handlers(self):
        defaults = (ROOT / "rootfs/etc/xdg/mimeapps.list").read_text()
        for scheme in ("http", "https"):
            self.assertIn(f"x-scheme-handler/{scheme}=meshtor-web.desktop", defaults)
        self.assertIn("Exec=/usr/local/bin/web %u", (ROOT / "rootfs/usr/share/applications/meshtor-web.desktop").read_text())
        self.assertNotIn("firefox-esr", (ROOT / "assemble.sh").read_text())
