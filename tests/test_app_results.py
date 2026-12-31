"""Exercise live result buttons on a private display, without starting the desktop."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(os.getenv("MESHTOR_TEST_DISPLAY") and
                     os.getenv("MESHTOR_TEST_DISPLAY") == os.getenv("DISPLAY"),
                     "Set MESHTOR_TEST_DISPLAY to the isolated GTK test display")
class AppResultsTest(unittest.TestCase):
    def test_home_and_footer_status_spacing(self):
        with patch.object(sys, "path", sys.path.copy()):
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
            import desktop
        home = Mock(page="Home")
        with patch.object(desktop, "OFFLINE", False):
            for count, state, line in ((0, False, "CONNECTING · 0 DIRECT PEERS"),
                                       (1, True, "TOR READY · 1 DIRECT PEER"),
                                       (14, True, "TOR READY · 14 DIRECT PEERS")):
                home.info = dict(peers=count, connected=state, web=True)
                desktop.Desktop.connection(home)
                home.flag.set_text.assert_called_with(line)
                status, peers = line.split(" · ")
                home.indicator.set_text.assert_called_with(f"{peers.lower()} · {status}")

    def test_shipped_application_drawings_exist(self):
        with patch.object(sys, "path", sys.path.copy()):
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
            import desktop
            import identity
        for name in desktop.APP_GLYPHS.values():
            self.assertIn(name, identity.GLYPHS)

    def test_filter_rebinds_buttons_and_drops_hidden_actions(self):
        with patch.object(sys, "path", sys.path.copy()):
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
            import desktop
        box = desktop.column()
        self.addCleanup(box.destroy)
        results = desktop.AppResults(box, 3)
        clicks = []
        results.put(0, "Terminal", lambda: clicks.append("terminal"), "utilities-terminal-symbolic")
        results.put(1, "Web", lambda: clicks.append("web"), None)
        button, icon, title = results.cells[0]
        hidden = results.cells[1][0]
        results.reset(["Rain benchmark"], False)
        results.put(0, "Rain benchmark", lambda: clicks.append("rain"), "utilities-system-monitor-symbolic")
        self.assertIs(button, results.cells[0][0])
        self.assertEqual(title.get_text(), "Rain benchmark")
        self.assertEqual(icon.get_icon_name()[0], "utilities-system-monitor-symbolic")
        self.assertEqual(button.get_accessible().get_name(), "Rain benchmark")
        self.assertFalse(hidden.get_visible())
        button.clicked()
        hidden.clicked()
        results.reset([], False)
        self.assertTrue(results.empty.get_visible())
        button.clicked()
        self.assertEqual(clicks, ["rain"])
