"""The same panel and shortcuts must work on both desktop profiles."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import layout


class Layout(unittest.TestCase):
    def test_restart_safe_windows(self):
        sample = """<openbox_config>
<desktops><number>1</number><names><!--example--></names></desktops>
<keyboard>
  <keybind key="W-A-s"><action name="Execute"><command>speech</command></action></keybind>
  <keybind key="W-S-Right"><action name="DirectionalCycleWindows"/></keybind>
</keyboard>
</openbox_config>"""
        result = layout.windows(sample)
        self.assertEqual(layout.windows(result), result)
        root = ElementTree.fromstring(result)
        self.assertEqual(root.findtext("desktops/number"), str(len(layout.DESKS)))
        self.assertEqual(tuple(n.text for n in root.findall("desktops/names/name")), layout.DESKS)
        self.assertEqual(len(root.findall("keyboard/keybind")), 6)
        self.assertEqual(root.findtext("keyboard/keybind[@key='W-Right']/action/x"), "50%")
        self.assertEqual(root.findtext("keyboard/keybind[@key='W-A-s']/action/command"), "speech")
        self.assertRaises(ValueError, layout.windows, "<openbox_config/>")

    def test_pin_only_shipped_apps(self):
        sample = "launcher_item_app = x.desktop\nlauncher_item_app = y.desktop\npanel_size = 100% 30\n"
        for ember in (True, False):
            panel = layout.panel(sample, ember)
            self.assertEqual(layout.panel(panel, ember), panel)
            self.assertIn("taskbar_mode = single_desktop", panel)
            self.assertIn("taskbar_name = 0", panel)
            self.assertIn("launcher_item_app = agent-garrett.desktop", panel)
            self.assertNotIn("multi_desktop", panel)
            self.assertEqual(panel.count("launcher_item_app = "), len(layout.PINS))
            self.assertIn("launcher_item_app = meshtor-home.desktop", panel)
            self.assertIn("task_thumbnail = 0", panel)
            self.assertNotIn("x.desktop", panel)
