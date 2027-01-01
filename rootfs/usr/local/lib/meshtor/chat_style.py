"""Local room decoration and plain-text profile cards. No transport extensions."""
from collections import OrderedDict
import tkinter as tk

import cabinet
import desk
import studio

PREFIX = "Profile @"
PRESETS = {"Chat default": "", "Breakwater": "print1-000110-aa381b",
           "Last train": "print1-112001-ffc270", "Glasshouse": "print1-220210-d5e87f"}


def profile_line(person):
    if not cabinet.person(person):
        raise ValueError("Invalid profile")
    # Remain legible on older clients. A literal bar in prose is a broken bar in the draft.
    return PREFIX + " | ".join(person[k].replace("|", "¦") for k in ("name", "status", "bio", "code", "avatar"))


def profile(body):
    if not body.startswith(PREFIX) or len(body) > 480:
        return None
    parts = body[len(PREFIX):].split(" | ")
    if len(parts) == 5:
        card = dict(zip(("name", "status", "bio", "code", "avatar"), parts))
        if cabinet.person(card):
            return card
    return None


def portrait(parent, pixels, palette, size):
    image = tk.PhotoImage(master=parent, width=8, height=8)
    colors = (palette.panel, palette.text, palette.muted, palette.accent)
    for y in range(8):
        for x in range(8):
            image.put(colors[int(pixels[y*8+x])], (x, y))
    return image.zoom(size)


def show(parent, member):
    if not member:
        return
    w = tk.Toplevel(parent)
    desk.init(w, "Shared profile", 486, 320, "friends")
    w.transient(parent)
    w.grab_set()
    if isinstance(parent, tk.Toplevel):
        w.bind("<Destroy>", lambda e: parent.grab_set() if e.widget is w and parent.winfo_exists() else None)
    p = studio.Look("chat", code=member["code"]).palette
    panel = desk.box(w, p.panel, padx=19, pady=18)
    panel.pack(fill="both", expand=True)
    w.picture = portrait(w, member["avatar"], p, 9)
    desk.label(panel, "", image=w.picture).pack(side="left", anchor="n", padx=(0, 16))
    desk.label(panel, "@" + member["name"], p.accent, 15, True).pack(fill="x")
    for key in ("status", "bio"):
        desk.label(panel, member[key], p.text, 11, wraplength=325).pack(fill="x", pady=4)
    foot = desk.box(w, padx=12, pady=10)
    foot.pack(fill="x", side="bottom")
    desk.button(foot, "Close", w.destroy).pack(side="right")
    desk.label(foot, "Self-reported profile. Check addresses under My identity.",
               desk.DIM, 10, wraplength=336).pack(side="left")
    w.bind("<Escape>", lambda _: w.destroy())


class RoomStyle:
    """Remember up to 32 choices until Chat closes. Never write destination IDs to disk."""
    def __init__(self, chat):
        self.chat = chat
        self.choices = OrderedDict()
        self.image = None
        self.applied = None

    def set(self, code="", pixels="", times=True, highlight=False):
        key = self.chat.draft_key()
        self.choices.pop(key, None)
        if code or pixels or not times or highlight:
            self.choices[key] = (code, pixels, times, highlight)
            if len(self.choices) > 32:
                self.choices.popitem(last=False)
        self.apply()

    def apply(self):
        c = self.chat
        value = self.choices.get(c.draft_key()) if c.page in ("chat", "thread") else None
        if value == self.applied:
            return
        self.applied = value
        code, pixels, times, highlight = value or ("", "", True, False)
        look = studio.Look("chat", code=code) if code else desk.LOOK
        p = look.palette if look else desk.THEME
        font = (look.face, 10 + look.size) if look and look.code else (desk.FONT, 11)
        spacing = (1, 3, 6)[look.spacing] if look and look.code else 3
        c.text.configure(font=font, spacing3=spacing, fg=p.text, bg=p.bg, selectbackground=p.raised,
                         selectforeground=p.text)
        c.compose.configure(font=font, bg=p.panel, fg=p.text, insertbackground=p.accent,
                            highlightcolor=p.accent, highlightbackground=p.edge,
                            selectbackground=p.raised, selectforeground=p.text)
        c.history.configure(bg=p.bg)
        c.empty.configure(bg=p.bg)
        c.empty_title.configure(bg=p.bg, fg=p.text)
        c.empty_note.configure(bg=p.bg, fg=p.muted)
        c.text.tag_configure("time", foreground=p.muted, elide=not times)
        c.text.tag_configure("link", foreground=p.accent)
        c.text.tag_configure("You", foreground=p.bg if highlight else p.accent,
                             background=p.accent if highlight else "")
        c.text.tag_configure("Peer", foreground=p.secondary)
        c.text.tag_configure("MeshTor", foreground=p.caution)
        self.image = portrait(c.title, pixels, p, 4) if pixels else None
        c.title.configure(image=self.image or "", compound="left" if pixels else "none",
                          padx=6 if pixels else 1)

    def editor(self):
        c = self.chat
        if c.page not in ("chat", "thread"):
            c.status("Open a conversation to change its style.")
            return
        key = c.draft_key()
        w = tk.Toplevel(c.root)
        desk.init(w, "Conversation style", 532, 444, "settings")
        w.transient(c.root)
        w.bind("<Escape>", lambda _: w.destroy())
        w.grab_set()
        main = desk.box(w, padx=20, pady=14)
        main.pack(fill="both", expand=True)
        drawer = cabinet.read()
        options = {**PRESETS, **{"Saved · " + k: v for k, v in drawer["prints"].items()}}
        marks = {"None": "", **{"Stamp · " + k: v for k, v in drawer["badges"].items()},
                 **{"@" + k: v["avatar"] for k, v in drawer["people"].items()}}
        code, art, clock, mine = self.choices.get(key, ("", "", True, False))
        if code not in options.values():
            options["Current print"] = code
        if art not in marks.values():
            marks["Current emblem"] = art
        desk.label(main, "For this conversation", desk.TEXT, 14, True).pack(fill="x")
        desk.label(main, "Only you see these changes. They last until Chat closes.", desk.DIM).pack(fill="x", pady=4)

        def menu(title, items, current):
            row = desk.box(main)
            row.pack(fill="x", pady=3)
            desk.label(row, title, desk.TEXT, 10, True, width=11).pack(side="left")
            variable = tk.StringVar(w, next(k for k, v in items.items() if v == current))
            item = tk.OptionMenu(row, variable, *items)
            item.configure(bg=desk.PANEL, fg=desk.TEXT, activebackground=desk.TILE, activeforeground=desk.MINT,
                           relief="flat", highlightthickness=0, anchor="w", width=1)
            item["menu"].configure(bg=desk.PANEL, fg=desk.TEXT, activebackground=desk.MINT,
                                   activeforeground=desk.BG, tearoff=0)
            item.pack(side="left", fill="x", expand=True)
            return variable

        def toggle(parent, text, initial):
            variable = tk.BooleanVar(w, initial)
            tk.Checkbutton(parent, text=text, variable=variable, bg=desk.BG, fg=desk.TEXT,
                           activebackground=desk.BG, activeforeground=desk.MINT,
                           selectcolor=desk.TILE, highlightthickness=0).pack(side="left", padx=(0, 15))
            return variable

        style = menu("Print", options, code)
        mark = menu("Emblem", marks, art)
        flags = desk.box(main)
        flags.pack(fill="x", pady=3)
        times = toggle(flags, "Show times", clock)
        highlight = toggle(flags, "Highlight my name", mine)
        commands = desk.box(main)
        commands.pack(fill="x", pady=5)

        def available():
            return key == c.draft_key() and c.page in ("chat", "thread")

        def apply(reset=False):
            if available():
                if reset:
                    self.set()
                else:
                    self.set(options[style.get()], marks[mark.get()], times.get(), highlight.get())
            w.destroy()

        desk.button(commands, "Reset room", lambda: apply(True)).pack(side="left")
        desk.button(commands, "Apply style", apply, True).pack(side="right")
        desk.box(main, desk.LINE, height=1).pack(fill="x", pady=10)
        desk.label(main, "My profiles", desk.TEXT, 13, True).pack(fill="x")
        people = drawer["people"]
        if not people:
            desk.label(main, "Draw your first avatar under Web → Studio → Profiles. "
                       "Reopen this window to choose it.", desk.DIM, 10, wraplength=458).pack(fill="x", pady=7)
            return
        chosen = menu("Profile", {"@"+k: k for k in people}, next(iter(people)))
        note = desk.label(main, "A card includes your name, status, bio, print and avatar. "
                          "Review it in the draft before sending.", desk.DIM, 9, wraplength=460)
        note.pack(fill="x", pady=3)
        buttons = desk.box(main)
        buttons.pack(fill="x", pady=4)

        def use_name():
            c.set_name(chosen.get()[1:])
            w.destroy()

        def draft():
            if not available() or c.compose.get():
                note.configure(text="Keep your existing draft. Clear it first to insert a profile.", fg=desk.WARN)
                return
            c.compose.insert(0, profile_line(people[chosen.get()[1:]]))
            w.destroy()
            c.compose.focus_set()

        if not c.private:
            desk.button(buttons, "Set public name", use_name).pack(side="left")
        desk.button(buttons, "View", lambda: show(w, people[chosen.get()[1:]])).pack(side="left", padx=6)
        desk.button(buttons, "Place in draft", draft).pack(side="right")
