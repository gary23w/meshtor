"""Small shared Tk widgets. No network or persistent settings."""
import os
import subprocess
import tkinter as tk
import appearance

FONT = "DejaVu Sans"
MONO = "DejaVu Sans Mono"
THEME = appearance.THEMES[appearance.read()]
BG, PANEL, LINE, TILE = THEME.bg, THEME.panel, THEME.edge, THEME.raised
MINT, TEXT, DIM, HEADING = THEME.accent, THEME.text, THEME.muted, THEME.heading
GOLD, BLUE, WARN = THEME.caution, THEME.secondary, THEME.danger


def init(root, title, width, height, icon=None):
    root.title(title)
    root.configure(bg=BG)
    width = min(width, root.winfo_screenwidth() - 32)
    height = min(height, root.winfo_screenheight() - 78)
    root.geometry(f"{width}x{height}+{max(0,(root.winfo_screenwidth()-width)//2)}"
                  f"+{max(0,(root.winfo_screenheight()-height)//2-20)}")
    if icon:
        root._icon = tk.PhotoImage(file=THEME.app_icon(icon))
    else:
        root._icon = getattr(root.master, "_icon", None) or tk.PhotoImage(file=THEME.icon)
    root.iconphoto(True, root._icon)
    root.option_add("*Font", "{DejaVu Sans} 10")
    root.option_add("*selectBackground", LINE)
    root.option_add("*selectForeground", TEXT)
    root.option_add("*Scrollbar.background", TILE)
    root.option_add("*Scrollbar.activeBackground", MINT)
    root.option_add("*Scrollbar.troughColor", BG)
    root.option_add("*Scrollbar.borderWidth", 0)
    root.option_add("*Scrollbar.highlightThickness", 0)
    root.option_add("*Scrollbar.width", 9)
    root.option_add("*Scrollbar.relief", "flat")
    root.option_add("*Scrollbar.elementBorderWidth", 0)
    if isinstance(root, tk.Tk):
        text_menus(root)


def text_menus(root):
    """Provide the same edit menu on chat history and input fields."""
    if getattr(root, "_edit_menu", None):
        return
    menu = tk.Menu(root, tearoff=False, bg=PANEL, fg=TEXT,
                   activebackground=MINT, activeforeground=BG)
    root._edit_menu = menu

    def popup(event):
        widget = event.widget
        widget.focus_set()
        menu.delete(0, "end")
        readonly = str(widget["state"]) != "normal"
        masked = isinstance(widget, tk.Entry) and bool(widget["show"])
        for title, key, action in (("Cut", "X", "Cut"), ("Copy", "C", "Copy"),
                                   ("Paste", "V", "Paste"), ("Select all", "A", "SelectAll")):
            if (readonly and action in ("Cut", "Paste")) or (masked and action in ("Cut", "Copy")):
                continue
            menu.add_command(label=title, accelerator="Ctrl+" + key,
                             command=lambda a=action: widget.event_generate("<<" + a + ">>"))
        if event.num == 3:
            menu.tk_popup(event.x_root, event.y_root)
        else:
            menu.tk_popup(widget.winfo_rootx() + 10, widget.winfo_rooty() + 10)
        return "break"

    def select_all(event):
        event.widget.event_generate("<<SelectAll>>")
        return "break"

    for kind in ("Entry", "Text"):
        for binding in ("<Button-3>", "<Shift-F10>", "<Menu>"):
            root.bind_class(kind, binding, popup)
        root.bind_class(kind, "<Control-a>", select_all)


def box(parent, bg=None, **kw):
    return tk.Frame(parent, bg=bg or parent["bg"], **kw)


def label(parent, text, color=TEXT, size=10, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    justify="left", font=(HEADING if bold else FONT, size, "bold" if bold else "normal"), **kw)


def button(parent, title, action, accent=False, **kw):
    return tk.Button(parent, text=title, command=action, relief="flat", bd=0,
                     font=(FONT, 10, "bold" if accent else "normal"),
                     cursor="hand2", padx=12, pady=8, bg=MINT if accent else TILE,
                     fg=BG if accent else TEXT, disabledforeground=LINE if accent else DIM,
                     highlightthickness=1, highlightbackground=MINT if accent else LINE, highlightcolor=BLUE,
                     activebackground=BLUE if accent else LINE,
                     activeforeground=BG if accent else MINT, **kw)


def field(parent, **kw):
    return tk.Entry(parent, bg=PANEL if parent["bg"] == BG else BG, fg=TEXT, insertbackground=MINT, relief="flat",
                    highlightthickness=1, highlightcolor=MINT, highlightbackground=LINE,
                    font=(FONT, 11), bd=4, **kw)


def launch(*args):
    subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def term(*args, title="Terminal"):
    launch("xterm", "-title", title, "-fa", "DejaVu Sans Mono", "-fs", "11", "-geometry",
           "86x32", "-bg", BG, "-fg", TEXT, "-cr", MINT,
           *(["-e", *args] if args else []))


def heading(parent, title, note):
    bar = box(parent)
    bar.pack(fill="x")
    icon = parent.winfo_toplevel()._icon.subsample(2)
    mark = label(bar, "", image=icon)
    mark.icon = icon
    mark.pack(side="left", padx=(0, 10))
    label(bar, title, TEXT, 18, True).pack(side="left")
    label(parent, note, DIM, 10).pack(anchor="w", pady=(6, 0))


def tile(parent, row, col, name, note, action):
    card = box(parent, BG, highlightthickness=1, highlightbackground=BG, highlightcolor=MINT,
               padx=10, pady=7, takefocus=True)
    card.grid(row=row, column=col, padx=6, pady=1, sticky="nsew")
    box(card, LINE, height=1).pack(fill="x", pady=(0, 9))
    label(card, name, TEXT, 11, True).pack(fill="x")
    label(card, note, DIM, 9, wraplength=208).pack(fill="x", pady=(4, 0))
    for widget in (card, *card.winfo_children()):
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _e: action())
        for event in ["<Enter>", "<FocusIn>"]:
            widget.bind(event, lambda _e: card.config(highlightbackground=MINT))
        for event in ["<Leave>", "<FocusOut>"]:
            widget.bind(event, lambda _e: card.config(highlightbackground=BG))
    card.bind("<Return>", lambda _e: action())
    card.bind("<space>", lambda _e: action())
