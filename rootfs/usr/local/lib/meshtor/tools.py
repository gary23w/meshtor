import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import *
import rendering
import wallpaper


def sync_backing(event):
    # Tk makes every card and label a separate X window. Retain their
    # parent on VirGL so exposing Tools doesn't repaint every child.
    global backing
    if event.widget is not root:
        return
    requested = rendering.retain_static(virtio, accelerated)
    if requested and not backing:
        backing = wallpaper.retain_windows(root.winfo_id())
    elif backing and not requested:
        wallpaper.release_windows(backing)
        backing = None


installed = Path("/etc/meshtor-installed").is_file()
root = tk.Tk(className="MeshTools")
backing = None
virtio = Path("/sys/module/virtio_gpu").exists()
accelerated = os.environ.get("MESHTOR_ACCELERATED") == "1"
if virtio and accelerated:
    root.bind("<Map>", sync_backing)
    root.bind("<FocusIn>", sync_backing)
init(root, "Tools", 824, 610, "tools")
body = box(root, padx=18, pady=15)
body.pack(fill="both", expand=True)
heading(body, "Tools", "Files and settings stay on this encrypted disk." if installed else "Live session. Changes last until shutdown.")
grid = box(body)
grid.pack(fill="both", expand=True, pady=10)
for i in range(3):
    grid.columnconfigure(i, weight=1, uniform="cards")
items = [
    ("Files", "Browse files and downloads", lambda: launch("pcmanfm", str(Path.home()))),
    ("Text editor", "Write notes or scripts", lambda: launch("mousepad")),
    ("Software", "Browsers and Debian packages", lambda: term("apps", title="Software")),
    ("Friends", "Create or join a private room", lambda: launch("friends")),
    ("Share files", "Open a private group", lambda: launch("share")),
    ("Python 3", "Interactive console", lambda: term("python3", title="Python")),
    ("Host a room", "Start a chat in Terminal", lambda: term("room", title="Host a room")),
    ("Join a room", "Room ID and password", lambda: term("chat", "-", "-", title="Join a room")),
    ("System monitor", "Activity and memory", lambda: term("htop", title="System monitor")),
    ("Serve", "Private engine network", lambda: term("serve", title="Serve a network")),
    ("Connect", "Engine ID and password", lambda: term("connect", "-", "-", title="Connect")),
    ("Terminal", "Git, nano, jq, curl and more", lambda: term()),
]
for i, (title, note, action) in enumerate(items):
    grid.rowconfigure(i // 3, weight=1)
    tile(grid, i // 3, i % 3, title, note, action)
label(body, "Use your login password to install trusted software." if installed else "Only install trusted software. Owner access is an optional boot menu choice.", DIM, 9).pack(anchor="w")
try:
    root.mainloop()
finally:
    if backing:
        wallpaper.release_windows(backing)
