"""Build the desktop profiles once, without adding a session process."""
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from appearance import DEFAULT, THEMES, gtk_css
from window_roles import APPLICATIONS

DESKS = ("Browse", "Build", "Play")
PANEL_HEIGHT = 38
# Keep Studio's saved shortcut names paired with their launchers when pins move.
PINNED_APPS = {"web": "meshtor-web", "mail": "meshtor-mail", "garrett": "agent-garrett",
               "files": "pcmanfm", "terminal": "xfce4-terminal", "editor": "geany"}
PINS = ("meshtor-home", *PINNED_APPS.values())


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
    config = config.replace("<name>sans</name>", "<name>DejaVu Sans</name>")
    config = config.replace("<size>8</size>", "<size>9</size>")
    # Openbox derives the clickable square from the title font, independently
    # of the frame padding. Leave room for the complete 15px masks at 96 dpi.
    config = re.sub(r'(<font place="(?:Active|Inactive)Window">[^<]*<name>[^<]+</name>\s*<size>)\d+',
                    r'\g<1>13', config)
    ElementTree.fromstring(config)
    return config


def panel_inks(p):
    # Shipped tint2 background IDs, in order. Selected windows get an
    # underline that stays visible even if the window is covered.
    result = []
    for bg, edge, sides in ((p.panel, p.edge, "T"), (p.panel, p.panel, "B"),
                            (p.raised, p.accent, "B"), (p.raised, p.caution, "B"),
                            (p.panel, p.edge, "TBLR")):
        block = dict(rounded="0", border_sides=sides, border_width="2" if sides == "B" else "1")
        for state, fill, line in (("", bg, edge), ("_hover", p.raised, p.secondary),
                                  ("_pressed", p.bg, p.accent)):
            block["background_color" + state] = fill + " 100"
            block["border_color" + state] = line + " 100"
        result.append(block)
    return result


def panel(config, theme):
    # tint2 draws this button itself, without another clock or polling process.
    config = config.partition("# MeshTor session button")[0].rstrip()
    values = {
        "panel_items": "LTSPC",
        "panel_size": f"100% {PANEL_HEIGHT}", "launcher_padding": "6 4 7", "launcher_icon_size": "24",
        "taskbar_mode": "single_desktop", "taskbar_name": "0", "taskbar_name_padding": "7 3", "taskbar_padding": "2 2 3",
        "taskbar_name_active_background_id": "3", "taskbar_name_active_font_color": theme.accent + " 100",
        "taskbar_name_font_color": theme.muted + " 100",
        "taskbar_name_font": "DejaVu Sans Bold 9", "task_font": theme.face + " 10",
        "task_centered": "0", "task_padding": "8 3 6", "task_thumbnail": "0", "clock_padding": "9 0",
        "task_font_color": theme.muted + " 100", "task_active_font_color": theme.text + " 100",
        "clock_font_color": theme.text + " 100", "tooltip_font_color": theme.text + " 100",
        "time1_font": "DejaVu Sans Mono Bold 10", "time2_font": theme.face + " 8",
        "time2_format": "%a %d %b", "clock_rclick_command": "/usr/local/bin/mesh-home --toggle",
    }
    if theme.variant == "garrett":
        values.update(launcher_icon_asb="100 -100 0", task_icon_asb="100 -100 0",
                      task_active_icon_asb="100 -100 0", systray_icon_asb="100 -100 0")
    home = f"/usr/local/share/meshtor/{theme.variant}-home.desktop"
    inks = iter(panel_inks(theme))
    background = {}
    output, pinned = [], False
    for line in config.splitlines():
        key = line.partition("=")[0].strip()
        if key == "rounded":
            background = next(inks, {})
        if key in background:
            output.append(f"{key} = {background[key]}")
        elif key == "launcher_item_app":
            if not pinned:
                for name in PINS:
                    item = home if name == "meshtor-home" else f"{name}.desktop"
                    if name in PIN_ICONS:
                        item = f"/usr/local/share/meshtor/{theme.variant}-{name}.desktop"
                    output.append(f"launcher_item_app = {item}")
                pinned = True
        elif key in values:
            output.append(f"{key} = {values.pop(key)}")
        else:
            output.append(line)
    if not pinned:
        raise ValueError("Missing tint2 launchers")
    output.extend(f"{k} = {v}" for k, v in values.items())
    output.extend(("", "# MeshTor session button", "button = new", "button_text = ⇥",
                   "button_font = DejaVu Sans Bold 16", f"button_font_color = {theme.text} 100",
                   "button_padding = 8 4 0", "button_centered = 1", "button_background_id = 0",
                   "button_tooltip = Log out · Hold Super and tap F9 twice for immediate logout",
                   "button_lclick_command = /usr/local/bin/mesh-home --logout"))
    return "\n".join(output) + "\n"


def profile(root, theme):
    if theme.variant == "standard":
        return root / "etc/xdg/openbox/rc.xml", root / "etc/xdg/tint2/tint2rc"
    share = root / "usr/local/share/meshtor"
    return share / f"{theme.variant}.xml", share / f"{theme.variant}.panel"


PIN_ICONS = {"agent-garrett": ("Agent Garrett", "agent-garrett"),
             **{name: APPLICATIONS[name] for name in PINS if name in APPLICATIONS}}


def install_frame(root, p, *, folder=None, justify="left"):
    folder = folder or root / "usr/share/themes" / p.system_name
    frame = folder / "openbox-3"
    frame.mkdir(parents=True, exist_ok=True)
    (frame / "themerc").write_text(f"""border.width: 1
padding.width: 6
padding.height: 5
window.client.padding.width: 0
window.handle.width: 0
window.label.text.justify: {justify}
window.active.border.color: {p.edge}
window.inactive.border.color: {p.edge}
window.*.client.color: {p.bg}
window.*.title.bg: flat
window.active.title.bg.color: {p.raised}
window.inactive.title.bg.color: {p.panel}
window.*.label.bg: parentrelative
window.*.button.*.bg: parentrelative
window.active.button.*.image.color: {p.text}
window.inactive.button.*.image.color: {p.muted}
window.*.button.*.pressed.image.color: {p.secondary}
window.*.button.*.hover.image.color: {p.accent}
window.*.button.close.hover.image.color: {p.danger}
window.active.label.text.color: {p.text}
window.inactive.label.text.color: {p.muted}
window.*.title.separator.color: {p.edge}
menu.border.width: 1
menu.border.color: {p.edge}
menu.separator.color: {p.edge}
menu.items.text.color: {p.text}
menu.items.disabled.text.color: {p.muted}
menu.items.active.text.color: {p.bg}
menu.items.active.disabled.text.color: {p.muted}
menu.items.bg: flat
menu.items.bg.color: {p.panel}
menu.items.active.bg: flat
menu.items.active.bg.color: {p.accent}
menu.title.text.color: {p.text}
menu.title.bg: flat
menu.title.bg.color: {p.raised}
osd.border.width: 1
osd.border.color: {p.edge}
osd.bg: flat
osd.bg.color: {p.panel}
osd.hilight.bg: flat
osd.hilight.bg.color: {p.accent}
osd.unhilight.bg: flat
osd.unhilight.bg.color: {p.edge}
osd.label.bg: flat
osd.label.bg.color: {p.raised}
osd.label.text.color: {p.text}
""")
    gtk = folder / "gtk-3.0"
    gtk.mkdir(exist_ok=True)
    (gtk / "gtk-dark.css").write_text(
        '@import url("resource:///org/gtk/libgtk/theme/Adwaita/gtk-contained-dark.css");\n'
        + gtk_css(p) + f"""
        toolbar, menubar, headerbar, statusbar {{background:{p.panel};color:{p.text};}}
        .view, textview text {{background-color:{p.bg};color:{p.text};}}
        treeview.view, iconview.view {{background:{p.bg};color:{p.text};}}
        treeview.view:selected, treeview.view:selected:focus, iconview.view:selected,
        iconview.view:selected:focus, textview text selection {{background:{p.raised};color:{p.accent};}}
        treeview.view header button {{background:{p.panel};color:{p.muted};}}
        paned separator {{background:{p.edge};}}
        """)


def install(root):
    share = root / "usr/local/share/meshtor"
    apps = root / "usr/share/applications"
    home = (apps / "meshtor-home.desktop").read_text()
    base_rc, base_bar = profile(root, THEMES[DEFAULT])
    config, panel_config = windows(base_rc.read_text()), base_bar.read_text()
    for theme in THEMES.values():
        install_frame(root, theme)
        rc, bar = profile(root, theme)
        rc.write_text(config.replace("<name>MeshTor</name>", f"<name>{theme.system_name}</name>"))
        bar.write_text(panel(panel_config, theme))
        (share / f"{theme.variant}-home.desktop").write_text(
            home.replace("Icon=meshtor\n", f"Icon={theme.icon}\n"))
        for app, (label, glyph) in PIN_ICONS.items():
            # Only change the main entry, keeping executable, arguments and actions intact.
            raw = (apps / f"{app}.desktop").read_text()
            raw = re.sub(r"(?m)^Name=.*", f"Name={label}", raw, count=1)
            raw = re.sub(r"(?m)^Icon=.*", f"Icon={theme.app_icon(glyph)}", raw, count=1)
            (share / f"{theme.variant}-{app}.desktop").write_text(raw)
    for name in PINS:
        if not (root / f"usr/share/applications/{name}.desktop").is_file():
            raise ValueError(f"Missing launcher for {name}")


if __name__ == "__main__":
    install(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/"))
