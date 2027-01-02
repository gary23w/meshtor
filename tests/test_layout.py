"""The same panel and shortcuts must work on every desktop profile."""
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import layout


class Layout(unittest.TestCase):
    def test_build_matching_window_panel_and_icon_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apps = root / "usr/share/applications"
            apps.mkdir(parents=True)
            for pin in layout.PINS:
                (apps / f"{pin}.desktop").write_text("[Desktop Entry]\nIcon=meshtor\n")
            for theme in layout.THEMES.values():
                rc, bar = layout.profile(root, theme)
                rc.parent.mkdir(parents=True, exist_ok=True)
                rc.write_text("<config><desktops><number>1</number><names></names></desktops>"
                              "<keyboard></keyboard></config>")
                bar.parent.mkdir(parents=True, exist_ok=True)
                bar.write_text("launcher_item_app = example.desktop\n")
            layout.install(root)
            for theme in layout.THEMES.values():
                rc, bar = layout.profile(root, theme)
                self.assertIn("<name>Browse</name>", rc.read_text())
                folder = root / "usr/share/themes" / theme.system_name
                self.assertIn(f"window.active.title.bg.color: {theme.raised}",
                              (folder / "openbox-3/themerc").read_text())
                css = (folder / "gtk-3.0/gtk-dark.css").read_text()
                self.assertIn(f"color:{theme.accent}", css)
                for side in ("top", "bottom", "left", "right"):
                    for state in ("hover", "checked"):
                        selector = f"notebook > header.{side} > tabs > tab:{state}"
                        self.assertIn("box-shadow:none", css.split(selector, 1)[1].split("}", 1)[0])
                for name, (_, icon) in layout.PIN_ICONS.items():
                    launcher = root / "usr/local/share/meshtor" / f"{theme.variant}-{name}.desktop"
                    self.assertIn(f"Icon={theme.app_icon(icon)}", launcher.read_text())
                pin = next(line.split(" = ")[1] for line in bar.read_text().splitlines()
                           if line.startswith("launcher_item_app = "))
                self.assertIn(f"Icon={theme.icon}\n", (root / pin.lstrip("/")).read_text())

    def test_restart_safe_windows(self):
        sample = """<openbox_config>
<desktops><number>1</number><names><!--example--></names></desktops>
<theme><font place="ActiveWindow"><name>sans</name><size>8</size></font></theme>
<keyboard>
  <keybind key="W-A-s"><action name="Execute"><command>speech</command></action></keybind>
  <keybind key="W-S-Right"><action name="DirectionalCycleWindows"/></keybind>
</keyboard>
</openbox_config>"""
        result = layout.windows(sample)
        self.assertEqual(layout.windows(result), result)
        root = ElementTree.fromstring(result)
        self.assertEqual(root.findtext("desktops/number"), str(len(layout.DESKS)))
        self.assertEqual(root.findtext("theme/font/size"), "13")
        self.assertEqual(tuple(n.text for n in root.findall("desktops/names/name")), layout.DESKS)
        self.assertEqual(len(root.findall("keyboard/keybind")), 6)
        self.assertEqual(root.findtext("keyboard/keybind[@key='W-Right']/action/x"), "50%")
        self.assertEqual(root.findtext("keyboard/keybind[@key='W-A-s']/action/command"), "speech")
        self.assertRaises(ValueError, layout.windows, "<openbox_config/>")

    def test_rebuild_removes_old_task_underlines(self):
        old = "rounded = 0\nborder_width = 2\nborder_sides = B\nbackground_color = #000000 100\n"
        sample = old * 5 + "launcher_item_app = example.desktop\n"
        for theme in layout.THEMES.values():
            with self.subTest(theme=theme.label):
                panel = layout.panel(sample, theme)
                widths = [line for line in panel.splitlines() if line.startswith("border_width = ")]
                self.assertEqual(widths, [f"border_width = {n}" for n in (1, 0, 0, 0, 1)])
                fills = [line for line in panel.splitlines() if line.startswith("background_color = ")]
                self.assertEqual(fills[1], f"background_color = {theme.panel} 100")
                self.assertEqual(fills[2], f"background_color = {theme.raised} 100")
                self.assertIn(f"task_urgent_font_color = {theme.caution} 100", panel)
                self.assertEqual(layout.panel(panel, theme), panel)

    def test_pin_only_shipped_apps(self):
        sample = "launcher_item_app = x.desktop\nlauncher_item_app = y.desktop\npanel_size = 100% 30\ntask_centered = 1\n"
        for theme in layout.THEMES.values():
            panel = layout.panel(sample, theme)
            self.assertEqual(layout.panel(panel, theme), panel)
            self.assertIn("panel_items = LTSPC", panel)
            self.assertIn("button_text = ⇥", panel)
            self.assertNotIn("button_text = Log out", panel)
            self.assertEqual(panel.count("button_lclick_command = /usr/local/bin/mesh-home --logout"), 1)
            self.assertIn("taskbar_mode = single_desktop", panel)
            self.assertIn("taskbar_name = 0", panel)
            self.assertIn("task_centered = 0", panel)
            self.assertNotIn("task_centered = 1", panel)
            pins = [Path(line.split(" = ")[1]).stem for line in panel.splitlines()
                    if line.startswith("launcher_item_app = ")]
            self.assertEqual(pins[:5], [f"{theme.variant}-{app}" for app in
                                       ("home", "meshtor-web", "meshtor-mail", "agent-garrett", "pcmanfm")])
            self.assertNotIn("multi_desktop", panel)
            self.assertEqual(panel.count("launcher_item_app = "), len(layout.PINS))
            self.assertIn(f"launcher_item_app = /usr/local/share/meshtor/{theme.variant}-home.desktop", panel)
            self.assertIn(f"taskbar_name_active_font_color = {theme.accent} 100", panel)
            self.assertEqual("launcher_icon_asb = 100 -100 0" in panel, theme.variant == "garrett")
            self.assertIn("task_thumbnail = 0", panel)
            self.assertNotIn("x.desktop", panel)
