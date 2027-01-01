"""Offline checks for the landing page, local preference and test boundary."""
import base64
from hashlib import sha3_256
import http.client
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import appearance
import identity
import portal
from hub import Hub


class Desktop(unittest.TestCase):
    def test_startup_and_saved_themes(self):
        with tempfile.TemporaryDirectory() as home, patch("appearance.path", return_value=Path(home) / "appearance"):
            self.assertEqual(appearance.read(), "Standard")
            self.assertEqual(appearance.CHOICES[appearance.read()], "Loom")
            self.assertFalse(appearance.path().exists())
            for key in ("0rcus", "Agent Garrett", "Standard"):
                appearance.write(key)
                self.assertEqual(appearance.read(), key)
                self.assertEqual(appearance.path().read_bytes(), (key + "\n").encode("ascii"))
            for broken in (b"", b"0rcus", b"unknown\n", b"\xff", b"Agent Garrett\nextra"):
                appearance.path().write_bytes(broken)
                self.assertEqual(appearance.read(), "Standard")
            garrett = appearance.THEMES["Agent Garrett"]
            self.assertEqual((garrett.bg, garrett.text, garrett.accent), ("#000000", "#ffffff", "#ffffff"))

    def test_browser_and_desktop_use_the_same_palette(self):
        css = (portal.STATIC / "theme.css").read_text()
        for key, theme in appearance.THEMES.items():
            selector = ":root" if key == appearance.DEFAULT else f'body[data-theme="{key}"]'
            block = css.split(selector + "{", 1)[1].split("}", 1)[0]
            colors = dict(re.findall(r"--([a-z]+):(#[0-9a-f]{6})", block))
            with self.subTest(key=key):
                self.assertEqual(colors, dict(bg=theme.bg, panel=theme.panel, line=theme.edge,
                                              ink=theme.text, mut=theme.muted, accent=theme.accent,
                                              secondary=theme.secondary, raised=theme.raised,
                                              danger=theme.danger))

    def test_launcher_names(self):
        apps = ROOT / "rootfs/usr/share/applications"
        for filename, label in (("meshtor", "Home"), ("meshtor-home", "Start"),
                                ("meshtor-web", "Web"), ("meshtor-mail", "Mail")):
            entry = (apps / (filename + ".desktop")).read_text().splitlines()
            self.assertIn("Name=" + label, entry)

    @unittest.skipUnless(shutil.which("rsvg-convert"), "needs the ISO's SVG renderer")
    def test_desktop_icons_come_from_the_bundled_mark(self):
        def check_png(file, size):
            data = file.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            identity.install(root)
            icons = root / "usr/share/icons/hicolor"
            master = portal.STATIC / "mark.png"
            check_png(master, 256)
            self.assertIn(base64.b64encode(master.read_bytes()),
                          (icons / "scalable/apps/meshtor.svg").read_bytes())
            for size in (16, 24, 32, 48, 64, 128, 256):
                check_png(icons / f"{size}x{size}/apps/meshtor.png", size)
                check_png(icons / f"{size}x{size}/apps/agent-garrett.png", size)
            variants = set()
            for theme in appearance.THEMES.values():
                mark = root / theme.icon.lstrip("/")
                check_png(mark, 128)
                check_png(root / theme.app_icon("agent-garrett").lstrip("/"), 128)
                variants.add(mark.read_bytes())
                for name in identity.GLYPHS:
                    check_png(root / theme.app_icon(name).lstrip("/"), 64)
            self.assertEqual(len(variants), len(appearance.THEMES))

    def test_published_library_addresses(self):
        data = json.loads((portal.STATIC / "sites.json").read_text())
        self.assertGreaterEqual(len(data), 15)
        self.assertEqual(len({s["url"] for s in data}), len(data))
        for site in data:
            with self.subTest(name=site["name"]):
                self.assertRegex(site["source"], r"^https://[a-z0-9.-]+(/.*)?$")
                if site["name"] == "Hacker News":
                    self.assertEqual(site["category"], "News")
                    self.assertEqual(site["url"], "https://news.ycombinator.com/")
                    self.assertEqual(site["source"], site["url"])
                    self.assertIn("HTTPS over Tor", site["description"])
                    continue
                self.assertRegex(site["url"], r"^https?://(www\.)?[a-z2-7]{56}\.onion/[a-z0-9/.-]*$")
                host = urlsplit(site["url"]).hostname.split(".")[-2]
                raw = base64.b32decode(host.upper())
                self.assertEqual(raw[-1], 3)
                checksum = sha3_256(b".onion checksum" + raw[:32] + raw[-1:]).digest()
                self.assertEqual(checksum[:2], raw[32:34])
                self.assertIn(site["category"], ("Search", "News", "Mail", "Software", "Guides"))

    def test_portal_theme_is_local_and_not_in_network_data(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with patch("appearance.path", return_value=Path(home.name) / "config" / "appearance"):
            hub = Hub("offline", "/nonexistent")
            self.addCleanup(hub.close)
            server = portal.LocalServer(hub, 0)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            original = hub.state()
            def request(data, token=server.token):
                conn = http.client.HTTPConnection(server.host, timeout=3)
                headers = {"Origin":"http://" + server.host, "X-MeshTor":token,
                           "Content-Type":"application/json"}
                conn.request("POST", "/api", json.dumps(data), headers)
                res = conn.getresponse()
                body = res.read()
                conn.close()
                return res.status, json.loads(body) if body else None
            initial = request(dict(action="state"))[1]
            self.assertEqual(initial["theme"], "Standard")
            self.assertEqual(dict(initial["themes"]), appearance.CHOICES)
            change = dict(action="appearance",theme="Agent Garrett")
            self.assertEqual(request(change,"wrong")[0], 403)
            self.assertEqual(request(dict(action="appearance",theme="../x"))[0], 400)
            self.assertEqual(request(dict(action="appearance",theme=[]))[0], 400)
            self.assertFalse(appearance.path().exists())
            for key in ("Agent Garrett", "0rcus", "Standard"):
                self.assertEqual(request(dict(action="appearance",theme=key)), (200, {"theme":key}))
                self.assertEqual(appearance.read(), key)
                self.assertEqual(request(dict(action="state"))[1]["theme"], key)
                conn = http.client.HTTPConnection(server.host, timeout=3)
                conn.request("GET", "/")
                self.assertIn(f'<body data-theme="{key}">'.encode(), conn.getresponse().read())
                conn.close()
                self.assertEqual(hub.state(), original)

    def test_all_portal_assets_bundled(self):
        for asset, _ in portal.FILES.values():
            path = (portal.STATIC / asset).resolve()
            self.assertTrue(path.is_relative_to(ROOT / "rootfs/usr/local"))
            self.assertGreater(path.stat().st_size, 100)
        page = (portal.STATIC / "index.html").read_text()
        self.assertNotRegex(page, r'(?:src|href)="(?:https?:)?//')
        self.assertNotIn("preview.js",page)
        self.assertEqual(portal.FILES["/mark.png"], ("mark.png", "image/png"))
        self.assertIn(f'd="{identity.GLYPHS["web"]}"', page)
        self.assertIn('href="/mark.png"', page)
        self.assertNotIn("mtlab=", (ROOT / "grub.cfg").read_text())
        self.assertNotIn("vm_probe", (ROOT / "assemble.sh").read_text())
        self.assertFalse((LIB / "vm_probe.py").exists())
        self.assertFalse((ROOT / "rootfs/etc/systemd/system/mtprobe.service").exists())
