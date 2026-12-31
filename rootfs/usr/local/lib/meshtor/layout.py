"""Build the desktop profiles once, without adding a session process."""
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from appearance import THEMES

DESKS = ("Browse", "Build", "Play")
PINS = ("meshtor-home", "meshtor-web", "agent-garrett", "pcmanfm", "xfce4-terminal", "geany")


def windows(config):
    names = "".join(f"<name>{n}</name>" for n in DESKS)
    def replace(match):
        section = re.sub(r"<number>\d+</number>", f"<number>{len(DESKS)}</number>", match[0])
        return re.sub(r"<names>.*?</names>", f"<names>{names}</names>", section, flags=re.S)
    config = re.sub(r"<desktops>.*?</desktops>", replace, config, flags=re.S)
    if f"<names>{names}</names>" not in config:
        raise ValueError("Missing Openbox workspaces")
    # Only replace keys we own. Preserve Super+Shift+arrows and accessibility keys.
    for key, action in (("Left", "0"), ("Right", "50%"), ("Up", "ToggleMaximize"), ("Down", "Iconify")):
        if action in ("0", "50%"):
            actions = ('<action name="Unmaximize"/><action name="MoveResizeTo">'
                       f'<x>{action}</x><y>0</y><width>50%</width><height>100%</height></action>')
        else:
            actions = f'<action name="{action}"/>'
        config = re.sub(fr' *<keybind key="W-{key}">.*?</keybind>\n?', "", config, flags=re.S)
        config = config.replace("</keyboard>", f'  <keybind key="W-{key}">{actions}</keybind>\n</keyboard>')
    config = config.replace("<animateIconify>yes", "<animateIconify>no")
    config = config.replace("<drawContents>yes", "<drawContents>no")
    config = config.replace("<popupTime>875", "<popupTime>200")
    config = config.replace("pcmanfm /home/user", "pcmanfm")
    ElementTree.fromstring(config)
    return config


def panel(config, theme):
    values = {
        "panel_size": "100% 38", "launcher_padding": "6 4 7", "launcher_icon_size": "24",
        "taskbar_mode": "single_desktop", "taskbar_name": "0", "taskbar_name_padding": "7 3", "taskbar_padding": "2 2 3",
        "taskbar_name_active_background_id": "3", "taskbar_name_active_font_color": theme.accent + " 100",
        "taskbar_name_font_color": theme.muted + " 100",
        "taskbar_name_font": "DejaVu Sans Bold 9", "task_font": "DejaVu Sans 9",
        "task_padding": "4 3 4", "task_thumbnail": "0", "clock_padding": "9 0",
        "time2_format": "%a %d %b", "clock_rclick_command": "wmctrl -x -a MeshHome",
    }
    if theme.variant == "garrett":
        values.update(launcher_icon_asb="100 -100 0", task_icon_asb="100 -100 0",
                      task_active_icon_asb="100 -100 0", systray_icon_asb="100 -100 0")
    home = f"/usr/local/share/meshtor/{theme.variant}-home.desktop"
    output, pinned = [], False
    for line in config.splitlines():
        key = line.partition("=")[0].strip()
        if key == "launcher_item_app":
            if not pinned:
                for name in PINS:
                    item = home if name == "meshtor-home" else f"{name}.desktop"
                    output.append(f"launcher_item_app = {item}")
                pinned = True
        elif key in values:
            output.append(f"{key} = {values.pop(key)}")
        else:
            output.append(line)
    if not pinned:
        raise ValueError("Missing tint2 launchers")
    output.extend(f"{k} = {v}" for k, v in values.items())
    return "\n".join(output) + "\n"


def profile(root, theme):
    if theme.variant == "standard":
        return root / "etc/xdg/openbox/rc.xml", root / "etc/xdg/tint2/tint2rc"
    share = root / "usr/local/share/meshtor"
    return share / f"{theme.variant}.xml", share / f"{theme.variant}.panel"


def install(root):
    share = root / "usr/local/share/meshtor"
    home = (root / "usr/share/applications/meshtor-home.desktop").read_text()
    for theme in THEMES.values():
        rc, bar = profile(root, theme)
        rc.write_text(windows(rc.read_text()))
        bar.write_text(panel(bar.read_text(), theme))
        (share / f"{theme.variant}-home.desktop").write_text(
            home.replace("Icon=meshtor\n", f"Icon={theme.icon}\n"))
    for name in PINS:
        if not (root / f"usr/share/applications/{name}.desktop").is_file():
            raise ValueError(f"Missing launcher for {name}")


if __name__ == "__main__":
    install(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/"))
