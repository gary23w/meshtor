"""Titles and themed icons shared by the desktop and its tool launchers."""
from pathlib import Path

import appearance


# Keep arguments, workspace names, invitations and credentials out of captions.
CONSOLES = {
    "wifi": ("Wi-Fi", "wifi"),
    "accounts": ("Accounts", "friends"),
    "apps": ("Software", "software"),
    "mesh-steam": ("Steam", "games"),
    "mesh-doom": ("Crispy Doom", "games"),
    "htop": ("System monitor", "load"),
    "mesh-graphics": ("Graphics report", "screen"),
    "nvim": ("Neovim", "code"),
    "python3": ("Python console", "code"),
    "room": ("Host a room", "chat"),
    "chat": ("Join a room", "chat"),
    "serve": ("Serve a network", "web"),
    "connect": ("Connect", "web"),
    "host": ("Host a game", "games"),
    "play": ("Join a game", "games"),
    "sunless": ("The Sunless Reach", "games"),
}


# Keys are the shipped .desktop filenames without their extension.
APPLICATIONS = {
    "pcmanfm": ("Files", "files"),
    "geany": ("Editor", "editor"),
    "org.xfce.mousepad": ("Text editor", "text"),
    "galculator": ("Calculator", "calc"),
    "atril": ("Document viewer", "book"),
    "org.xfce.ristretto": ("Image viewer", "photo"),
    "xarchiver": ("Archives", "archive"),
    "org.pulseaudio.pavucontrol": ("Volume control", "sound"),
    "jstest-gtk": ("Controller", "games"),
    "tint2conf": ("Panel settings", "panel"),
    "debian-xterm": ("XTerm", "terminal"),
    "debian-uxterm": ("UXTerm", "terminal"),
    "xfce4-terminal": ("Terminal", "terminal"),
    "meshtor-web": ("Web", "web"),
    "meshtor-mail": ("Mail", "mail"),
    "htop": CONSOLES["htop"],
    "nvim": CONSOLES["nvim"],
    "org.xfce.mousepad-settings": ("Text editor settings", "settings"),
    "xfce4-terminal-settings": ("Terminal settings", "tools"),
    "pcmanfm-desktop-pref": ("Desktop preferences", "screen"),
}


def terminal(*cmd, palette=None, directory=None, managed=False):
    """Return an argument vector. Only the fixed tool name selects a window role."""
    palette = palette or appearance.resolve(appearance.read())
    program = Path(cmd[0]).name if cmd else ""
    title, glyph = CONSOLES.get(program, ("Terminal", "terminal"))
    if program == "apps" and len(cmd) > 1:
        title = {"--shared": "Shared apps", "--install": "Install software"}.get(cmd[1], title)
    if managed:
        title += " · Garrett"
    elif directory and not cmd:
        title += " · Project"
    role = program if program in CONSOLES else "terminal"
    args = ["/usr/bin/xfce4-terminal", "--disable-server", "--title=" + title,
            "--icon=" + palette.app_icon(glyph), "--role=meshtor-" + role]
    if cmd or directory:
        args.append("--dynamic-title-mode=none")
    if directory:
        args.append("--working-directory=" + str(directory))
    if cmd:
        args.extend(("--execute", *cmd))
    return args
