"""Small shared Tk widgets. No network or persistent settings."""
import os
import subprocess
import tkinter as tk

BG = "#0a141f"
PANEL = "#112331"
TILE = "#183040"
LINE = "#274352"
MINT = "#76f2c7"
BLUE = "#96caff"
GOLD = "#ffca82"
TEXT = "#eff7fc"
DIM = "#acbfcd"
WARN = "#ff9f99"
FONT = "DejaVu Sans"


def init(root, title, width, height):
    root.title(title)
    root.configure(bg=BG)
    width = min(width, root.winfo_screenwidth() - 32)
    height = min(height, root.winfo_screenheight() - 78)
    root.geometry(f"{width}x{height}+{max(0,(root.winfo_screenwidth()-width)//2)}"
                  f"+{max(0,(root.winfo_screenheight()-height)//2-20)}")
    root._icon = tk.PhotoImage(file="/usr/share/pixmaps/meshtor.png")
    root.iconphoto(True, root._icon)
    root.option_add("*Font", "{DejaVu Sans} 10")
    root.option_add("*selectBackground", LINE)
    root.option_add("*selectForeground", TEXT)


def box(parent, bg=None, **kw):
    return tk.Frame(parent, bg=bg or parent["bg"], **kw)


def label(parent, text, color=TEXT, size=10, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    justify="left", font=(FONT, size, "bold" if bold else "normal"), **kw)


def button(parent, title, action, accent=False, **kw):
    return tk.Button(parent, text=title, command=action, relief="flat", bd=0,
                     font=(FONT, 10, "bold" if accent else "normal"),
                     cursor="hand2", padx=12, pady=8, bg=MINT if accent else TILE,
                     fg=BG if accent else TEXT, disabledforeground="#6e8798",
                     highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE,
                     activebackground=BLUE, activeforeground=BG, **kw)


def field(parent, **kw):
    return tk.Entry(parent, bg="#07121d", fg=TEXT, insertbackground=MINT, relief="flat",
                    highlightthickness=1, highlightcolor=MINT, highlightbackground=LINE,
                    font=(FONT, 11), **kw)


def launch(*args):
    subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def term(*args, title="Terminal"):
    launch("xterm", "-title", title, "-fa", "DejaVu Sans Mono", "-fs", "11", "-geometry",
           "86x32", "-bg", "#0e1b28", "-fg", "#edf5fa", "-cr", "#6de4c0",
           *(["-e", *args] if args else []))


def tile(parent, row, col, name, note, action, color=MINT):
    card = box(parent, PANEL, highlightthickness=1, highlightbackground=LINE,
               padx=14, pady=10, takefocus=True)
    card.grid(row=row, column=col, padx=5, pady=5, sticky="nsew")
    label(card, name, color, 12, True).pack(fill="x")
    label(card, note, DIM, 9, wraplength=208).pack(fill="x", pady=(4, 0))
    for widget in (card, *card.winfo_children()):
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _e: action())
        for event in ["<Enter>", "<FocusIn>"]:
            widget.bind(event, lambda _e: card.config(highlightbackground=color))
        for event in ["<Leave>", "<FocusOut>"]:
            widget.bind(event, lambda _e: card.config(highlightbackground=LINE))
    card.bind("<Return>", lambda _e: action())
    card.bind("<space>", lambda _e: action())
