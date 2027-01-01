"""Small shared Tk widgets. No network or persistent settings."""
import os
import subprocess
import tkinter as tk
import appearance
from window_roles import terminal

MONO = "DejaVu Sans Mono"
THEME = appearance.resolve(appearance.read())
FONT = THEME.face
BG, PANEL, LINE, TILE = THEME.bg, THEME.panel, THEME.edge, THEME.raised
MINT, TEXT, DIM, HEADING = THEME.accent, THEME.text, THEME.muted, THEME.heading
GOLD, BLUE, WARN = THEME.caution, THEME.secondary, THEME.danger
LOOK = None


def use_print(app):
    """Select this process's palette before the application imports the widgets."""
    global LOOK, THEME, FONT, BG, PANEL, LINE, TILE, MINT, TEXT, DIM, HEADING, GOLD, BLUE, WARN
    from studio import Look
    LOOK = Look(app)
    THEME = LOOK.palette
    FONT = LOOK.face if LOOK.code else THEME.face
    BG, PANEL, LINE, TILE = THEME.bg, THEME.panel, THEME.edge, THEME.raised
    MINT, TEXT, DIM, HEADING = THEME.accent, THEME.text, THEME.muted, THEME.heading
    GOLD, BLUE, WARN = THEME.caution, THEME.secondary, THEME.danger


def illustration(parent, width):
    pixbuf = LOOK.picture(width) if LOOK else None
    if pixbuf:
        image = tk.PhotoImage(master=parent, data=pixbuf.save_to_bufferv("png", [], [])[1])
        item = tk.Label(parent, image=image, bg=parent["bg"], bd=0, padx=0, pady=0)
        item.image = image
        return item


def init(root, title, width, height, icon=None):
    root.title(title)
    root.configure(bg=BG)
    import start_panel
    fit = start_panel.scale_for(root.winfo_screenwidth(), root.winfo_screenheight(),
                                appearance.personal().scale)
    fit = min(fit, max(100, min(root.winfo_screenwidth()*100//width, root.winfo_screenheight()*100//height)))
    if isinstance(root, tk.Tk):
        root.tk.call("tk", "scaling", (96 / 72) * fit / 100 * THEME.pixels / 15)
    width = min(round(width*fit/100), root.winfo_screenwidth() - 32)
    height = min(round(height*fit/100), root.winfo_screenheight() - round(78*fit/100))
    root.geometry(f"{width}x{height}+{max(0,(root.winfo_screenwidth()-width)//2)}"
                  f"+{max(0,(root.winfo_screenheight()-height)//2-20)}")
    if icon:
        root._icon = tk.PhotoImage(master=root, file=THEME.app_icon(icon))
    else:
        root._icon = getattr(root.master, "_icon", None) or tk.PhotoImage(master=root, file=THEME.icon)
    # A child window must never change the default icon of its siblings.
    root.iconphoto(isinstance(root, tk.Tk), root._icon)
    root.option_add("*Font", (FONT, 10))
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


def label(parent, text, color=None, size=10, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color or TEXT, anchor="w",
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


def term(*args):
    launch(*terminal(*args, palette=THEME))


def heading(parent, title, note):
    bar = box(parent)
    bar.pack(fill="x")
    icon = parent.winfo_toplevel()._icon.subsample(2)
    mark = label(bar, "", image=icon)
    mark.icon = icon
    mark.pack(side="left", padx=(0, 10))
    label(bar, title, TEXT, 18, True).pack(side="left")
    if LOOK and LOOK.pin:
        label(bar, LOOK.pin, MINT, 16).pack(side="left", padx=9)
    picture = illustration(bar, 108)
    if picture:
        picture.pack(side="right")
    label(parent, note, DIM, 10).pack(anchor="w", pady=(6, 0))


def tile(parent, row, col, name, note, action):
    card = box(parent, BG, highlightthickness=1, highlightbackground=BG, highlightcolor=MINT,
               padx=10, pady=7, takefocus=True)
    card.grid(row=row, column=col, padx=6, pady=1, sticky="nsew")
    box(card, LINE, height=1).pack(fill="x", pady=(0, 9))
    label(card, name, TEXT, 11, True).pack(fill="x")
    size, space = (8 + LOOK.size, 2 + LOOK.spacing * 2) if LOOK and LOOK.code else (9, 4)
    label(card, note, DIM, size, wraplength=208).pack(fill="x", pady=(space, 0))
    for widget in (card, *card.winfo_children()):
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _e: action())
        for event in ["<Enter>", "<FocusIn>"]:
            widget.bind(event, lambda _e: card.config(highlightbackground=MINT))
        for event in ["<Leave>", "<FocusOut>"]:
            widget.bind(event, lambda _e: card.config(highlightbackground=BG))
    card.bind("<Return>", lambda _e: action())
    card.bind("<space>", lambda _e: action())
