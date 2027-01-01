import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import desk
desk.use_print("tools")
from desk import *

root = tk.Tk(className="MeshGames")
init(root, "Games", 820, 604, "games")
body = box(root, padx=20, pady=18)
body.pack(fill="both", expand=True)
heading(body, "Games", "Play offline or start a private game over Tor.")
flight = box(body)
flight.pack(fill="x", pady=(10, 0))
for i, (mode, title) in enumerate((("rush", "Meridian Rush"), ("patrol", "Vesper Patrol"))):
    flight.columnconfigure(i, weight=1, uniform="flight")
    button(flight, title, lambda game=mode: launch(
        "python3", "-I", "-B", "/usr/local/lib/meshtor/flight_game.py", game), True
    ).grid(row=0, column=i, sticky="ew", padx=4)
flight.columnconfigure(2, weight=1, uniform="flight")
button(flight, "Luanti · Minetest", lambda: launch(
    "python3", "-I", "-B", "/usr/local/lib/meshtor/blocks.py"), True
).grid(row=0, column=2, sticky="ew", padx=4)
top = box(body)
top.pack(fill="x", pady=(10, 0))
for i in range(3):
    top.columnconfigure(i, weight=1, uniform="top")
tile(top, 0, 0, "The Sunless Reach", "Solo adventure", lambda: term("sunless"))
tile(top, 0, 1, "Host a game", "Start a world and invite friends", lambda: term("host"))
tile(top, 0, 2, "Join a game", "Use a game ID and password", lambda: term("play", "-", "-"))

# Only packaged executables, never names received over the network.
games = """net bridges mines solo tents untangle flood fifteen blackbox cube dominosa filling flip
galaxies guess inertia keen lightup loopy magnets map mosaic netslide palisade pattern pearl
pegs range rect samegame signpost singles sixteen slant towers tracks twiddle undead unequal unruly""".split()
names = dict(net="Net", solo="Solo", rect="Rectangles", lightup="Light Up", blackbox="Black Box",
             samegame="Same Game", tracks="Train Tracks")
grid = box(body)
grid.pack(fill="both", expand=True, pady=10)
for i in range(4):
    grid.columnconfigure(i, weight=1, uniform="puzzles")
nav = box(body)
nav.pack(fill="x")
page = 0


def show(number):
    global page
    page = number % ((len(games) + 15) // 16)
    for w in grid.winfo_children():
        w.destroy()
    for i, name in enumerate(games[page * 16:page * 16 + 16]):
        exe = "/usr/games/sgt-" + name
        btn = button(grid, names.get(name, name.title()), lambda path=exe: launch("/usr/bin/env", "GTK_THEME=Adwaita", path))
        btn.grid(row=i // 4, column=i % 4, sticky="nsew", padx=3, pady=3)
        grid.rowconfigure(i // 4, weight=1)
    count.configure(text=f"Simon Tatham’s puzzles · {page + 1} of {(len(games)+15)//16}")


count = label(nav, "", DIM)
count.pack(side="left")
button(nav, "Orbit catch", lambda: launch("python3", "-I", "/usr/local/lib/meshtor/orbit.py")).pack(side="left", padx=8)
button(nav, "Next", lambda: show(page + 1), True).pack(side="right")
button(nav, "Previous", lambda: show(page - 1)).pack(side="right", padx=8)
show(0)
root.mainloop()
