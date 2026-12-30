import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import *

installed = Path("/etc/meshtor-installed").is_file()
root = tk.Tk(className="MeshTools")
init(root, "MeshTor · Tools", 824, 610)
body = box(root, padx=18, pady=15)
body.pack(fill="both", expand=True)
label(body, "Tools", TEXT, 20, True).pack(anchor="w")
label(body, "Files, settings and apps stay on this encrypted disk." if installed else "The desktop runs as user. Changes last until shutdown.", DIM).pack(anchor="w")
grid = box(body)
grid.pack(fill="both", expand=True, pady=10)
for i in range(3):
    grid.columnconfigure(i, weight=1, uniform="cards")
items = [
    ("Files", "Browse files and downloads", lambda: launch("pcmanfm", str(Path.home()))),
    ("Text editor", "Write notes or scripts", lambda: launch("mousepad")),
    ("Software", "Browsers and Debian packages", lambda: term("apps", title="Software")),
    ("Private network", "Create, join or re-host", lambda: launch("friends")),
    ("Share files", "Open a private group", lambda: launch("share")),
    ("Python 3", "Interactive console", lambda: term("python3", title="Python")),
    ("Host a room", "Classic MeshTor chatroom", lambda: term("room", title="Host a room")),
    ("Join a room", "Room ID and password", lambda: term("chat", "-", "-", title="Join a room")),
    ("System monitor", "Activity and memory", lambda: term("htop", title="System monitor")),
    ("Serve", "Private engine network", lambda: term("serve", title="Serve a network")),
    ("Connect", "Engine ID and password", lambda: term("connect", "-", "-", title="Connect")),
    ("Terminal", "Git, nano, jq, curl and more", lambda: term()),
]
for i, (title, note, action) in enumerate(items):
    grid.rowconfigure(i // 3, weight=1)
    tile(grid, i // 3, i % 3, title, note, action, [MINT, BLUE, GOLD][i % 3])
label(body, "Use your login password to install trusted software." if installed else "Only install trusted software. Owner access is an optional boot menu choice.", DIM, 9).pack(anchor="w")
root.mainloop()
