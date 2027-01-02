"""Chat client for a single in-memory public or private MeshTor network."""
import collections
from contextlib import suppress
import json
import queue
import re
import socket
import sys
import threading
import time
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox

sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    import desk
    desk.use_print("chat")
from desk import *
from shelf import Shelf, ALL
from discussions import CREDENTIAL, HANDLE, Discussions, Message, line, post_id
from chat_internets import Internets, invitation
from chat_feed import Feed
import chat_style
import networks

CONTROL = "/run/meshtor/control"


def valid_text(value):
    return (isinstance(value, str) and value.strip() and len(value.encode()) <= 480
            and all(unicodedata.category(c)[0] != "C" for c in value))


def short(addr):
    return addr[2:12]


def format_size(size):
    return f"{size / 1048576:.1f} MiB" if size >= 1048576 else f"{max(1, (size + 1023) // 1024)} KiB"


class PrivateSession:
    """One open Chat window. Never stored in saved networks or sent to a peer."""

    def __init__(self, command):
        self.secret = bytearray(os.urandom(32))
        self.host = command == "NEW" or command.startswith("HOST ")
        self.initial = command
        self.address = self.invite = ""
        self.joined = False

    def command(self):
        cmd = self.initial
        if self.invite:
            role = "HOST" if self.host else ("REJOIN" if self.joined else "JOIN")
            cmd = role + " " + self.invite
        return "ROOM\nKEEP " + self.secret.hex() + "\n" + cmd

    def accept(self, address, invite):
        if not address or not re.fullmatch(r"[A-Z2-7]{5}(?:-[A-Z2-7]{5}){4}-[A-Z2-7]{4}", invite):
            return False
        if self.address:
            return self.address == address and self.invite == invite
        if self.initial != "NEW" and self.initial.partition(" ")[2].replace("-", "") != invite.replace("-", ""):
            return False
        self.address, self.invite = address, invite
        self.initial = ""
        return True

    def close(self):
        self.secret[:] = bytes(len(self.secret))
        self.initial = self.address = self.invite = ""
        self.joined = False


class Link:
    def __init__(self, command, notify):
        self.lines = queue.Queue(maxsize=200)
        self.outgoing = queue.Queue(maxsize=64)
        self.sock = socket.socket(socket.AF_UNIX)
        self.closed = threading.Event()
        self.notify = notify
        threading.Thread(target=self.read, args=(command,), daemon=True).start()

    def emit(self, event):
        self.lines.put(event)
        # A full wake socket already has a readable notification pending.
        with suppress(OSError):
            self.notify.send(b".")

    def read(self, command):
        try:
            self.sock.connect(CONTROL)
            self.sock.sendall(command.encode() + b"\n")
            del command
            threading.Thread(target=self.write, daemon=True).start()
            with self.sock.makefile("rb") as f:
                while True:
                    raw = f.readline(50000)
                    if not raw or not raw.endswith(b"\n"):
                        break
                    self.emit(raw.decode().rstrip("\n").split("\t"))
        except (OSError, UnicodeError):
            pass
        finally:
            self.closed.set()
            with suppress(OSError):
                self.sock.shutdown(socket.SHUT_RDWR)
            self.sock.close()
            with suppress(queue.Full):
                self.outgoing.put_nowait(None)
            self.emit(["END"])

    def write(self):
        try:
            while not self.closed.is_set():
                packet = self.outgoing.get()
                if packet is None:
                    return
                self.sock.sendall(packet)
        except OSError:
            with suppress(OSError):
                self.sock.shutdown(socket.SHUT_RDWR)


def chooser(root):
    init(root, "Friends", 570, 476, "friends")
    view = box(root, padx=30, pady=24)
    view.pack(fill="both", expand=True)
    heading = box(view)
    heading.pack(fill="x")
    label(heading, "Friends", MINT, 12, True).pack(side="left")
    if networks.available():
        saved = button(heading, "Saved networks", lambda: bookmarks())
        saved.configure(pady=4)
        saved.pack(side="right")
    label(view, "Private network", TEXT, 18, True).pack(fill="x", pady=(5, 10))
    label(view, "Chat and share files in a private room. Give the code "
          "only to people you trust. Anyone with it can join or host.", DIM,
          wraplength=484).pack(fill="x")
    button(view, "Create network", lambda: enter("NEW"), True).pack(fill="x", pady=18)
    label(view, "Network code", TEXT, 12, True).pack(fill="x")
    code = field(view, show="•", exportselection=False)
    code.pack(fill="x", ipady=7, pady=(7, 6))
    actions = box(view)
    actions.pack(fill="x")
    button(actions, "Join", lambda: enter("JOIN"), True).pack(side="left")
    button(actions, "Re-host", lambda: enter("HOST")).pack(side="left", padx=8)
    button(actions, "Show/hide", lambda: code.configure(show="" if code["show"] else "•")).pack(side="right")
    private_only = "meshtor.private" in Path("/proc/cmdline").read_text().split()
    state = "Global discovery is off." if private_only else "The global mesh stays connected."
    label(view, f"Re-host only if the original host has left. {state} Private rooms use "
          "their own identity and travel over Tor, including on the same Wi-Fi.",
          DIM, 9, wraplength=490).pack(fill="x", pady=16)
    issue = label(view, "", WARN)
    issue.pack(fill="x")

    def bookmarks():
        try:
            records = networks.saved()
        except (OSError, ValueError):
            issue.configure(text="Cannot open saved networks. Check the encrypted home folder.")
            return
        if not records:
            issue.configure(text="Open a room and choose Save network to keep its code.")
            return
        w = tk.Toplevel(root)
        init(w, "Saved networks", 514, 376)
        w.transient(root)
        panel = box(w, padx=22, pady=18)
        panel.pack(fill="both", expand=True)
        label(panel, "Saved networks", TEXT, 17, True).pack(fill="x")
        label(panel, "Join a running network or re-host it if the original host has left. "
              "Forgetting a code removes this copy only.", DIM, 10,
              wraplength=454).pack(fill="x", pady=(5, 10))
        rows = box(panel)
        rows.pack(fill="both", expand=True)
        scroll = tk.Scrollbar(rows)
        scroll.pack(side="right", fill="y")
        names = tk.Listbox(rows, bg=TILE, fg=TEXT, bd=0, highlightthickness=0,
                           selectbackground=MINT, selectforeground=BG, activestyle="none",
                           font=(FONT, 12), exportselection=False, yscrollcommand=scroll.set)
        scroll.configure(command=names.yview)
        names.pack(side="left", fill="both", expand=True)
        names.insert("end", *records)
        names.selection_set(0)

        def choose(action):
            if not names.curselection():
                return
            name = names.get(names.curselection()[0])
            if action == "FORGET":
                if not messagebox.askyesno("Forget network", f"Remove the saved code for {name}?",
                                           parent=w):
                    return
                try:
                    networks.forget(name, records[name])
                    issue.configure(text="Removed the saved code.", fg=MINT)
                except (ValueError, OSError):
                    issue.configure(text="Could not remove the code. Reopen saved networks.", fg=WARN)
                w.destroy()
                return
            w.destroy()
            enter(action, records[name])

        bar = box(panel)
        bar.pack(side="bottom", fill="x", pady=(12, 0))
        button(bar, "Join", lambda: choose("JOIN"), True).pack(side="left")
        button(bar, "Re-host", lambda: choose("HOST")).pack(side="left", padx=8)
        button(bar, "Forget", lambda: choose("FORGET")).pack(side="right")
        names.bind("<Return>", lambda _e: choose("JOIN"))
        names.focus_set()
        w.grab_set()

    def enter(mode, saved_code=None):
        command = mode
        if mode != "NEW":
            token = saved_code or code.get().replace("-", "").replace(" ", "").upper()
            if len(token) != 29 or not all(x in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567" for x in token):
                issue.configure(text="Enter the entire 29-character code. Dashes are optional.")
                return
            command += " " + token
        code.delete(0, "end")
        view.destroy()
        Chat(root, command)

    code.bind("<Return>", lambda _e: enter("JOIN"))
    code.focus_set()


class Chat:
    def __init__(self, root, mode=None):
        self.root = root
        self.private = mode is not None
        self.room_name = "Private room" if self.private else "Public chat"
        self.host = mode and mode.split(" ")[0] in ("HOST", "NEW")
        init(root, "Chat · Private" if self.private else "Chat", 1024, 662, "chat")
        root.minsize(724, 454)
        self.me = self.invite = self.name = ""
        self.peers = {}
        self.unread = collections.Counter()
        self.logs = collections.OrderedDict()
        self.drafts = collections.OrderedDict()
        self.pending = {}
        self.recent_public = collections.OrderedDict()
        self.outbox = collections.deque()
        self.flushing = False
        self.queue_public = not self.private and not set(Path("/proc/cmdline").read_text().split()).intersection(
            {"meshtor.offline", "meshtor.private"})
        self.seq = 0
        self.current, self.page, self.topic = ALL, "chat", ""
        self.previous_view = ("chat", "")
        self.discussions = Discussions()
        self.files_window = self.peer_job = self.feed_job = None
        self.ready = None
        if self.private:
            self.shelf = Shelf(self.send_event, self.file_notice, root.after, wait_offline=True)
        else:
            self.internets = Internets(self)

        self.left = box(root, PANEL, width=226, padx=14, pady=15)
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)
        masthead = box(self.left)
        masthead.pack(fill="x")
        self.mark = root._icon.subsample(2)
        label(masthead, "", image=self.mark).pack(side="left", padx=(0, 9))
        label(masthead, "Chat", TEXT, 16, True).pack(side="left")
        if LOOK and LOOK.pin:
            label(masthead, LOOK.pin, MINT, 16).pack(side="right")
        self.style = chat_style.RoomStyle(self)
        style_button = button(masthead, "Style", self.style.editor)
        style_button.configure(padx=6, pady=4)
        style_button.pack(side="right", padx=3)
        root.bind("<Control-Shift-S>", lambda _: self.style.editor())
        self.count = label(self.left, "Starting…", DIM, 9)
        self.count.pack(fill="x", pady=(4, 16))
        picture = illustration(self.left, 196)
        if picture:
            def resize(event):
                if event.widget is root:
                    if event.height >= 604 and not picture.winfo_manager():
                        picture.pack(after=self.count, fill="x", pady=(0, 12))
                    elif event.height < 604 and picture.winfo_manager():
                        picture.pack_forget()
            root.bind("<Configure>", resize, add="+")
        self.nav = {}
        routes = [("chat", self.room_name, lambda: self.select(ALL))]
        if not self.private:
            routes += [("threads", "Threads", lambda: self.browse("threads")),
                       ("internets", "Internets", lambda: self.browse("internets"))]
        for key, name, action in routes:
            item = button(self.left, name, action, anchor="w")
            item.configure(font=(FONT, 10, "bold"), highlightthickness=1, highlightbackground=PANEL, pady=6)
            item.pack(fill="x", pady=1)
            self.nav[key] = item
        self.identity = button(self.left, "My identity", self.show_id)
        self.identity.pack(side="bottom", fill="x")
        if self.private:
            self.bookmark = None
            if networks.available():
                self.bookmark = button(self.left, "Save network", self.save_network, state="disabled")
                self.bookmark.pack(side="bottom", fill="x", pady=(0, 6))
            self.reveal = button(self.left, "Network code", self.show_code, state="disabled")
            self.reveal.pack(side="bottom", fill="x", pady=6)
        else:
            button(self.left, "Friends", lambda: launch("friends")).pack(
                side="bottom", fill="x", pady=6)

        label(self.left, "Find people       Ctrl+K", DIM, 9, True).pack(fill="x", pady=(17, 5))
        self.filter = tk.StringVar(root)
        self.find = field(self.left, textvariable=self.filter, width=1)
        self.find.pack(fill="x", ipady=6)
        self.find.bind("<Return>", self.choose_peer)
        self.find.bind("<Down>", lambda _: self.neighbors.focus_set())
        self.filter.trace_add("write", lambda *_: self.schedule_people())
        area = box(self.left)
        area.pack(fill="both", expand=True, pady=(7, 8))
        scroll = tk.Scrollbar(area)
        scroll.pack(side="right", fill="y")
        self.peer_names = tk.Variable(root, value=())
        self.neighbors = tk.Listbox(area, bg=PANEL, fg=TEXT, bd=0, width=1, height=1,
            listvariable=self.peer_names, selectbackground=TILE, selectforeground=MINT, selectborderwidth=4,
            highlightbackground=PANEL, highlightcolor=LINE, highlightthickness=1,
            activestyle="none", exportselection=False, font=(FONT, 10), cursor="hand2",
            yscrollcommand=scroll.set)
        self.neighbors.pack(side="left", fill="both", expand=True)
        scroll.configure(command=self.neighbors.yview)
        self.neighbors.bind("<ButtonRelease-1>", self.choose_peer)
        self.neighbors.bind("<Return>", self.choose_peer)
        self.peer_empty = label(area, "Waiting for peers", DIM, 9)
        self.peer_ids, self.selected_peer_index = [], None
        box(root, LINE, width=1).pack(side="left", fill="y")
        self.main = box(root, padx=21, pady=17)
        self.main.pack(side="left", fill="both", expand=True)
        bar = box(self.main)
        bar.pack(fill="x")
        self.title = label(bar, self.room_name, TEXT, 17, True)
        self.title.pack(side="left")
        if self.private:
            self.files_button = button(bar, "Files", self.files)
            self.files_button.pack(side="right")
        else:
            self.action = button(bar, "Threads", lambda: self.browse("threads"))
            self.action.pack(side="right")
        self.note = label(self.main, "", DIM, 10)
        self.note.pack(fill="x", pady=(4, 12))
        self.main.bind("<Configure>", lambda e: self.wrap(e.width))
        box(self.main, LINE, height=1).pack(fill="x")
        self.bottom = box(self.main)
        self.bottom.pack(fill="x", side="bottom", pady=(6, 0))
        self.sendbtn = button(self.bottom, "Send", self.send_text, True)
        self.sendbtn.pack(side="right", padx=(9, 0), ipady=2)
        self.compose = field(self.bottom, width=1, exportselection=False, validate="key",
                             validatecommand=(root.register(self.limit_draft), "%P"))
        self.compose.pack(side="left", fill="x", expand=True, ipady=6)
        self.compose.bind("<Return>", lambda _: self.send_text())
        self.hint = label(self.main, "Connecting to the local service…", GOLD, 9)
        self.hint.pack(side="bottom", fill="x", pady=(8, 0))
        self.history = box(self.main)
        self.history.pack(fill="both", expand=True, pady=(8, 0))
        scroll = tk.Scrollbar(self.history)
        scroll.pack(side="right", fill="y")
        self.text = tk.Text(self.history, bg=BG, fg=TEXT, wrap="word", width=1, height=1,
                            bd=0, padx=4, pady=6, highlightthickness=0, yscrollcommand=scroll.set,
                            font=(FONT, 11), spacing3=3, state="disabled")
        self.text.pack(fill="both", expand=True)
        if LOOK and LOOK.code:
            self.text.configure(font=(LOOK.face, 10 + LOOK.size), spacing3=(1, 3, 6)[LOOK.spacing])
            self.compose.configure(font=(LOOK.face, 10 + LOOK.size))
        scroll.configure(command=self.text.yview)
        for name, color in [("You", MINT), ("Peer", BLUE), ("MeshTor", GOLD)]:
            self.text.tag_configure(name, foreground=color, font=(FONT, 10, "bold"))
        self.text.tag_configure("time", foreground=DIM, font=(MONO, 9))
        self.text.tag_configure("link", foreground=MINT, font=(FONT, 9), underline=True)
        for kind in ("peer", "reply", "visit", "profile"):
            self.text.tag_bind(kind, "<Enter>", lambda _: self.text.configure(cursor="hand2"))
            self.text.tag_bind(kind, "<Leave>", lambda _: self.text.configure(cursor="xterm"))
            self.text.tag_bind(kind, "<Button-1>", lambda e, k=kind: self.activate_message(e, k))
        self.empty = box(self.history)
        self.empty_title = label(self.empty, "", TEXT, 14, True)
        self.empty_title.pack()
        self.empty_note = label(self.empty, "", DIM, 10, wraplength=370)
        self.empty_note.configure(justify="center")
        self.empty_note.pack(pady=(7, 16))
        if not self.private:
            button(self.empty, "Browse Internets", lambda: self.browse("internets")).pack()
            self.feed = Feed(self)
            root.after(10000, self.check_directory)
            root.bind("<Alt-Key-2>", lambda _: self.browse("threads"))
            root.bind("<Alt-Key-3>", lambda _: self.browse("internets"))
            root.bind("<Control-f>", self.search_feed)
        root.bind("<Control-k>", self.search_people)
        for widget in (self.compose, self.find, *(() if self.private else (self.feed.search,))):
            # Run before Tk's Entry binding, where Ctrl+K deletes text.
            widget.bind("<Control-k>", self.search_people)
            if not self.private:
                widget.bind("<Control-f>", self.search_feed)
        root.bind("<Alt-Key-1>", lambda _: self.select(ALL))
        root.bind("<Escape>", self.back)
        self.wake, self.notify = socket.socketpair()
        self.wake.setblocking(False)
        self.notify.setblocking(False)
        self.session = PrivateSession(mode) if self.private else None
        self.retry_job = None
        self.link = Link(self.session.command() if self.private else "DESK", self.notify)
        root.createfilehandler(self.wake, tk.READABLE, self.pump)
        root.bind("<Destroy>", self.cleanup, add="+")
        if self.private:
            root.after(1000, self.expire_files)
        self.draw()
        self.render()
        self.compose.focus_set()

    def cleanup(self, event):
        if event.widget == self.root:
            if self.retry_job is not None:
                self.root.after_cancel(self.retry_job)
                self.retry_job = None
            if self.session:
                self.session.close()
                self.invite = ""
                if self.shelf.pending and self.shelf.pending["output"]:
                    with suppress(OSError):
                        self.shelf.pending["output"].close()
                self.shelf.pending = None
            self.root.deletefilehandler(self.wake)
            self.wake.close()
            self.notify.close()
            if hasattr(self.link, "sock"):
                with suppress(OSError):
                    self.link.sock.shutdown(socket.SHUT_RDWR)

    def expire_files(self):
        self.shelf.expire()
        self.root.after(1000, self.expire_files)

    def wrap(self, width):
        for widget in (self.note, self.hint):
            widget.configure(wraplength=max(300, width - 48))

    def limit_draft(self, value):
        if len(value) > 480:
            self.status("Too long. Paste one line of up to 480 UTF-8 bytes.", WARN)
            return False
        return True

    def set_name(self, value):
        self.name = value
        self.identity.configure(text="My identity" + ("   ·   @" + value[:8] if value else ""))

    def show_id(self):
        w = tk.Toplevel(self.root)
        init(w, "My identity", 548, 374 if not self.private else 272, "friends")
        w.transient(self.root)
        panel = box(w, padx=23, pady=18)
        panel.pack(fill="both", expand=True)
        for title, addr in (("MY SESSION ADDRESS", self.me), ("SELECTED PEER", self.current)):
            if addr == ALL:
                continue
            label(panel, title, MINT, 9, True).pack(fill="x")
            label(panel, addr or "Connecting…", TEXT, 10, wraplength=484).pack(fill="x", pady=(2, 9))
        label(panel, "Compare full addresses through a trusted channel. Names and short labels "
              "are for navigation only.", DIM, 10, wraplength=480).pack(fill="x")
        if not self.private:
            label(panel, "Public name   ·   optional", TEXT, 11, True).pack(fill="x", pady=(16, 5))
            entry = field(panel)
            entry.insert(0, self.name)
            entry.pack(fill="x", ipady=6)
            note = label(panel, "Included in new public posts only. Up to 16 letters, digits or underscores.",
                         DIM, 9, wraplength=474)
            note.pack(fill="x", pady=6)
            entry.focus_set()

        def save():
            if not self.private:
                value = entry.get().strip()
                if value and not HANDLE.fullmatch(value):
                    note.configure(text="Use 1–16 letters A–Z, digits or underscores, or leave it blank.", fg=WARN)
                    return
                self.set_name(value)
            w.destroy()

        button(panel, "Done", save, True).pack(side="bottom", anchor="e")
        w.bind("<Escape>", lambda _: w.destroy())
        w.bind("<Return>", lambda _: save())
        w.grab_set()

    def save_network(self):
        w = tk.Toplevel(self.root)
        init(w, "Save network", 520, 290, "friends")
        w.transient(self.root)
        panel = box(w, padx=22, pady=18)
        panel.pack(fill="both", expand=True)
        label(panel, "Save this network", TEXT, 17, True).pack(fill="x")
        label(panel, "Only the name and code are saved. Apps running as you can read "
              "the code while the disk is unlocked. Rejoin manually after each boot.",
              DIM, 10, wraplength=464).pack(fill="x", pady=(4, 10))
        label(panel, "Local name", MINT, 10, True).pack(fill="x")
        name = field(panel, exportselection=False)
        name.pack(fill="x", ipady=6, pady=5)
        issue = label(panel, "", WARN, 9, wraplength=454)
        issue.pack(fill="x")

        def save():
            value = name.get().strip()
            if not networks.valid_name(value):
                issue.configure(text="Choose a name between 1 and 40 characters.")
                return
            try:
                networks.save(value, self.invite)
            except FileExistsError:
                issue.configure(text="That name or network is already saved.")
                return
            except (ValueError, OSError):
                issue.configure(text="Could not save. Check the disk and the 64-network limit.")
                return
            w.destroy()
            self.status("Saved. In Friends, open Saved networks to return.", MINT)

        bar = box(panel)
        bar.pack(side="bottom", fill="x")
        button(bar, "Save network", save, True).pack(side="right")
        button(bar, "Cancel", w.destroy).pack(side="right", padx=8)
        name.bind("<Return>", lambda _e: save())
        name.focus_set()
        w.grab_set()

    def show_code(self):
        w = tk.Toplevel(self.root)
        init(w, "Network code", 536, 234, "privacy")
        panel = box(w, padx=20, pady=18)
        panel.pack(fill="both", expand=True)
        label(panel, "Only share through a trusted channel", GOLD, 14, True).pack(fill="x")
        label(panel, "Anyone with this code can join or re-host the group. Keep the "
              "host window open while friends join. Allow a few minutes.", DIM, 10, wraplength=473).pack(fill="x", pady=8)
        entry = field(panel, exportselection=False)
        entry.insert(0, self.invite)
        entry.config(state="readonly", readonlybackground=TILE, fg=MINT)
        entry.pack(fill="x", ipady=7)
        button(panel, "Hide code", w.destroy).pack(side="right", pady=10)

    def schedule_people(self):
        if self.peer_job is None:
            self.peer_job = self.root.after_idle(self.people)

    def people(self):
        self.peer_job = None
        query = self.filter.get().strip().casefold()
        names = self.discussions.names
        ids = set(self.peers) | set(self.logs) | set(self.drafts)
        ids.discard(ALL)
        if self.current != ALL:
            ids.add(self.current)
        recent = {k: i for i, k in enumerate(reversed(self.logs))}
        ids = [p for p in ids if not p.startswith("thread/") and
               (query in p or query in names.get(p, "").casefold())]
        ids.sort(key=lambda p: (not self.unread[p], p not in self.peers,
                                recent.get(p, 999), names.get(p, "").casefold(), p))
        rows = []
        for address in ids:
            suffix = f"  • {self.unread[address]}" if self.unread[address] else ""
            if address not in self.peers:
                suffix += "  left"
            elif not self.peers[address]:
                suffix += "  v1"
            display = short(address)
            if address in names:
                display = names[address][:9] + " · " + display[:5]
            rows.append(display + suffix)
        scroll = self.neighbors.yview()[0]
        if self.selected_peer_index is not None:
            self.neighbors.itemconfigure(self.selected_peer_index, bg=PANEL, fg=TEXT)
            self.selected_peer_index = None
        if ids != self.peer_ids or rows != getattr(self, "peer_rows", None):
            self.peer_ids, self.peer_rows = ids, rows
            self.peer_names.set(tuple(rows))
            self.neighbors.yview_moveto(scroll if not query else 0)
        self.neighbors.selection_clear(0, "end")
        if self.current in ids:
            pos = ids.index(self.current)
            self.selected_peer_index = pos
            self.neighbors.itemconfigure(pos, bg=TILE, fg=MINT)
            self.neighbors.activate(pos)
        elif ids:
            self.neighbors.activate(0)
        if ids:
            self.peer_empty.place_forget()
        else:
            self.peer_empty.configure(text="No matches" if query else "Waiting for peers")
            self.peer_empty.place(x=4, y=1)

    def choose_peer(self, event):
        if self.peer_job:
            self.root.after_cancel(self.peer_job)
            self.people()
        if self.peer_ids:
            if event.widget == self.find:
                index = 0
            elif event.num == 1:
                index = self.neighbors.nearest(event.y)
                bounds = self.neighbors.bbox(index)
                if not bounds or event.y >= bounds[1] + bounds[3]:
                    return "break"
            else:
                index = self.neighbors.index("active")
            peer = self.peer_ids[index]
            if self.peers.get(peer) is False:
                self.status("This peer needs a newer Chat client for direct messages.", GOLD)
            else:
                self.select(peer)
        return "break"

    def draw(self):
        total = len(self.peers)
        if self.me:
            self.count.configure(text=f"{total} connected" if total else "Looking for peers",
                                 fg=MINT if total else GOLD)
        self.schedule_people()
        active = "threads" if self.page == "thread" else self.page
        for key, item in self.nav.items():
            selected = active == key and self.current == ALL
            item.configure(bg=TILE if selected else PANEL, fg=MINT if selected else DIM,
                           highlightbackground=LINE if selected else PANEL)
        count = self.unread[ALL]
        self.nav["chat"].configure(text=self.room_name + (f"    • {count}" if count else ""))
        if self.current != ALL:
            title = "Direct  ·  " + short(self.current)
            note = "Only this peer receives your messages. Compare full addresses under My identity."
            if not self.private:
                self.action.configure(text="Send invite", command=self.internets.share,
                                      state="normal" if self.peers.get(self.current) else "disabled")
        elif self.private:
            title = self.room_name + (" · Host" if self.host else "")
            note = "All connected members can read this room. Anyone with the code can join."
        elif self.page == "internets":
            title, note = "Internets", "Discover public Internets across the mesh or return to yours."
            self.action.configure(text="Create or join", command=lambda: launch("web"), state="normal")
        elif self.page == "threads":
            title, note = "Threads", "Public conversations across the mesh. Select a post to read or reply."
            self.action.configure(text="New post", command=lambda: self.select(ALL), state="normal")
        elif self.page == "thread":
            title, note = "Public thread", "Replies are public. Only direct peers can receive private messages."
            self.action.configure(text="All threads", command=lambda: self.browse("threads"), state="normal")
        else:
            title, note = "Public chat", "Posts travel beyond your peers. Select a direct peer to message privately."
            self.action.configure(text="View threads", command=lambda: self.browse("threads"), state="normal")
        self.title.configure(text=title)
        self.note.configure(text=note)
        ready = bool(total) if self.current == ALL else self.peers.get(self.current, False)
        can_queue = self.queue_public and self.current == ALL and not ready
        self.sendbtn.configure(state="normal" if ready or can_queue else "disabled", bg=MINT if ready else PANEL, disabledforeground=DIM,
                               highlightbackground=MINT if ready else LINE,
                               text="Queue" if can_queue else "Reply" if self.page == "thread" else "Send")
        if self.page == "internets":
            return
        if self.ready != ready:
            self.ready = ready
            if not ready and self.me:
                msg = "This peer has left. Your draft stays in this conversation."
                if self.current == ALL:
                    msg = ("Queued public messages send when a peer connects. Keep Chat open."
                           if can_queue else "Sending starts when someone connects.")
                    if self.host:
                        msg = "Share your Network code privately to invite someone."
                self.status(msg, GOLD)
            elif ready:
                self.status("Connected   ·   Messages stay in this window until you close it.", DIM)

    def status(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def search_people(self, _):
        self.find.focus_set()
        self.find.selection_range(0, "end")
        return "break"

    def search_feed(self, _):
        if self.page not in ("threads", "internets"):
            self.browse("threads")
        self.feed.search.focus_set()
        self.feed.search.selection_range(0, "end")
        return "break"

    def back(self, _):
        if self.filter.get():
            self.filter.set("")
        elif self.page == "thread":
            self.browse("threads")
        elif self.page in ("internets", "threads") and self.feed.query.get():
            self.feed.query.set("")
        elif self.current != ALL and self.previous_view[0] != "chat":
            page, key = self.previous_view
            if page == "thread" and key in self.discussions.topics:
                self.open_thread(key)
            else:
                self.browse("threads" if page == "thread" else page)
        else:
            self.select(ALL)
        return "break"

    def check_directory(self):
        if self.page == "internets":
            self.internets.refresh()
        self.root.after(10000, self.check_directory)

    def schedule_feed(self):
        if self.feed_job is None:
            self.feed_job = self.root.after(65, self.refresh_feed)

    def refresh_feed(self):
        if self.feed_job:
            self.root.after_cancel(self.feed_job)
            self.feed_job = None
        if self.page in ("threads", "internets"):
            self.feed.refresh()

    def draft_key(self):
        return "thread/" + self.topic if self.topic else self.current

    def save_draft(self, key, value):
        self.drafts[key] = value
        self.drafts.move_to_end(key)
        if len(self.drafts) > 64:
            self.drafts.popitem(last=False)

    def change(self, page, destination=ALL, topic=""):
        if self.current == ALL and destination != ALL:
            self.previous_view = self.page, self.topic
        if self.page in ("chat", "thread"):
            if self.compose.get():
                self.save_draft(self.draft_key(), self.compose.get())
            self.compose.delete(0, "end")
        self.page, self.current, self.topic = page, destination, topic
        if hasattr(self, "style"):
            self.style.apply()
        self.ready = None
        self.status("")
        if page in ("threads", "internets"):
            self.history.pack_forget()
            self.bottom.pack_forget()
            self.feed.show()
        else:
            if not self.private:
                self.feed.panel.pack_forget()
            self.bottom.pack_forget()
            self.bottom.pack(side="bottom", fill="x", before=self.hint, pady=(6, 0))
            self.history.pack(fill="both", expand=True, pady=(8, 0))
            if page == "chat":
                self.unread.pop(destination, None)
            self.compose.insert(0, self.drafts.pop(self.draft_key(), ""))
            self.render()
            self.compose.focus_set()
        self.draw()

    def select(self, destination):
        self.change("chat", destination)

    def browse(self, page):
        self.change(page)
        if page == "internets":
            self.status("Checking local listings…")
            self.internets.refresh()

    def open_thread(self, key):
        if key in self.discussions.topics:
            self.change("thread", topic=key)
        else:
            self.status("This thread has left the recent discussion list.", GOLD)

    def mention(self, key):
        state = self.internets.snapshot
        if not state:
            return
        row = next((r for r in state["directory"] if r["id"] == key), None)
        if not row and not (state["active"] == key and state["listed"]):
            return
        if self.drafts.get(ALL):
            self.status("Finish your draft in Public chat before mentioning an Internet.", GOLD)
            return
        self.select(ALL)
        title = row["name"] if row else "Visit my listed Internet"
        self.compose.insert(0, f"Internet [{key}] {title}")
        self.status("Review this public post. It references a listing without including an invitation.", MINT)

    def accept(self, destination, address, body, mine=False, relay_id=""):
        if destination == ALL and CREDENTIAL.search(body):
            self.append(destination, "MeshTor", "A possible invitation or room code was hidden.")
            return
        if destination == ALL and not self.private:
            # A signed repair and a direct line can cross in either order.
            # A second intentional line on the same channel is still valid.
            if not mine:
                key = (relay_id or post_id(address, body), body)
                now = time.monotonic()
                prior = self.recent_public.get(key)
                balance = prior[0] if prior and now - prior[1] < 315 else 0
                delta = -1 if relay_id else 1
                self.recent_public[key] = (balance + delta, now)
                if balance * delta < 0:
                    return
                self.recent_public.move_to_end(key)
                if len(self.recent_public) > 2048:
                    self.recent_public.popitem(last=False)
            message = self.discussions.receive(address, body, mine, relay_id)
            if message.peer in self.discussions.names:
                self.schedule_people()
            if self.page == "threads":
                self.schedule_feed()
        else:
            author = "You" if mine else short(address)
            info = invitation(body) if not self.private and not mine else None
            if info:
                title = ("Locked Internet" if info["locked"] else "Internet") + "   ·   " + info["id"][:12]
                message = Message(author, title, address, invitation=body)
            else:
                message = Message(author, body, "" if mine else address)
        self.append(destination, message)

    def append(self, dest, name, body=None):
        message = name if isinstance(name, Message) else Message(name, body)
        if dest not in self.logs:
            self.logs[dest] = collections.deque(maxlen=150)
        history = self.logs[dest]
        expired = history[0] if len(history) == history.maxlen else None
        history.append(message)
        self.logs.move_to_end(dest)
        while len(self.logs) > 64:
            old = next(k for k in self.logs if k not in (ALL, self.current))
            self.logs.pop(old)
            self.unread.pop(old, None)
            self.schedule_people()
        page = getattr(self, "page", "chat")
        first_line = 1
        if page == "thread" and message.topic == self.topic:
            topic = self.discussions.topics.get(self.topic)
            if topic and topic.first is message:
                # The parent can arrive after a reply via a different path.
                self.render()
                return
            # Retain the original post above the newest 49 replies.
            expired = self.visible.pop(1) if len(self.visible) >= 50 else None
            first_line = 4
            self.visible.append(message)
        elif page != "chat" or dest != self.current:
            if message.author != "You":
                self.unread[dest] = min(999, self.unread[dest] + 1)
                if dest == ALL:
                    self.nav["chat"].configure(text=f"{self.room_name}    • {self.unread[dest]}")
                else:
                    self.schedule_people()
            return
        else:
            self.visible = history
        if hasattr(self, "empty"):
            self.empty.place_forget()
        # Preserve selection and scroll position while reading older messages.
        follow = self.text.yview()[1] >= .999 or message.author == "You"
        self.text.config(state="normal")
        try:
            if expired:
                lines = 3 + expired.body.count("\n")
                self.text.delete(f"{first_line}.0", f"{lines + first_line}.0")
            self.insert_message(message)
        finally:
            self.text.config(state="disabled")
        if follow:
            self.text.see("end")

    def insert_message(self, message):
        tag = message.author if message.author in ("You", "MeshTor") else "Peer"
        tags = (tag, "peer") if message.peer else (tag,)
        self.text.insert("end", message.author, tags, "     " + message.stamp, ("time",))
        if message.topic and self.page != "thread":
            self.text.insert("end", "      View thread", ("link", "reply"))
        if message.invitation or message.listing:
            action = "Review invite" if message.invitation else "View listing"
            self.text.insert("end", "      " + action, ("link", "visit"))
        member = chat_style.profile(message.body)
        if member:
            self.text.insert("end", "      View profile", ("link", "profile"))
            body = " · ".join(filter(None, ("@" + member["name"], member["status"], member["bio"])))
        else:
            body = message.body
        self.text.insert("end", "\n" + body + "\n\n", ())

    def activate_message(self, event, kind):
        row = int(self.text.index(f"@{event.x},{event.y}").split(".")[0])
        for message in self.visible:
            if row == 1:
                if kind == "reply" and message.topic:
                    self.open_thread(message.topic)
                elif kind == "profile":
                    chat_style.show(self.root, chat_style.profile(message.body))
                elif kind == "visit" and (message.listing or message.invitation):
                    self.internets.review(message.listing, message.invitation, message.peer)
                elif kind == "peer" and message.peer:
                    self.select(message.peer)
                break
            row -= 3 + message.body.count("\n")
        return "break"

    def render(self):
        if getattr(self, "page", "chat") == "thread":
            topic = self.discussions.topics.get(self.topic)
            self.visible = [topic.first, *topic.replies] if topic else []
        else:
            self.visible = self.logs.get(self.current, ())
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        for message in self.visible:
            self.insert_message(message)
        self.text.config(state="disabled")
        self.text.see("end")
        if not hasattr(self, "empty"):
            return
        if not self.visible:
            if self.current != ALL:
                title = "Direct message"
                note = "Check your peer’s address before sending an invitation or private details."
            elif self.private:
                title, note = "Your private room", "Use the network code to invite people you trust."
            else:
                title = "No posts yet"
                note = "Each post starts a public thread. Join a private room in Friends to limit who can read it."
            self.empty_title.configure(text=title)
            self.empty_note.configure(text=note)
            self.empty.place(relx=.5, rely=.46, anchor="center")
        else:
            self.empty.place_forget()

    def queue_line(self, payload, display, draft):
        if (not self.queue_public or not isinstance(display, str) or not valid_text(payload)
                or CREDENTIAL.search(payload) or len(self.outbox) >= 64):
            return False
        self.outbox.append((payload, display, draft))
        self.status(f"{len(self.outbox)} queued in memory for Public chat. Keep Chat open.", GOLD)
        self.schedule_flush()
        return True

    def schedule_flush(self):
        if self.outbox and self.me and self.peers and not self.flushing:
            self.flushing = True
            self.root.after(650, self.flush_public)

    def flush_public(self):
        self.flushing = False
        if not self.outbox or not self.me or not self.peers:
            return
        payload, display, draft = self.outbox[0]
        if self.transmit(ALL, payload, display, draft=draft):
            self.outbox.popleft()
        self.schedule_flush()

    def transmit(self, destination, payload, display=None, *, draft=None):
        if not self.peers or (destination != ALL and not self.peers.get(destination)):
            return False
        if display is not None and len(self.pending) >= 64:
            self.status("Waiting for earlier messages. Try again.", GOLD)
            return False
        self.seq += 1
        tag = str(self.seq)
        try:
            self.link.outgoing.put_nowait(f"{tag}\t{destination}\t{payload}\n".encode())
        except queue.Full:
            self.status("Local queue full. Try again.", WARN)
            return False
        if display is not None:
            public = payload if destination == ALL and not self.private else None
            self.pending[tag] = (destination, display, draft if draft is not None else self.draft_key(), public)
        return True

    def send_text(self):
        if self.page not in ("chat", "thread"):
            return
        value = self.compose.get()
        if not valid_text(value):
            self.status("Use a single line, up to 480 UTF-8 bytes.", WARN)
            return
        if CREDENTIAL.search(value):
            if self.current == ALL:
                self.status("Keep invitations and room codes out of group messages. Choose a trusted peer.", WARN)
                return
            peer, link = self.current, self.link
            if not messagebox.askyesno("Confirm private message",
                    f"This appears to contain a code or invitation. Send it only to this peer?\n\n{peer}",
                    parent=self.root, default="no") or peer != self.current or self.link != link:
                return
        if self.page == "thread" and self.topic not in self.discussions.topics:
            self.status("Thread expired. Start a new public post instead.", GOLD)
            return
        if self.private:
            payload = json.dumps({"t": "text", "body": value})
        elif self.current == ALL:
            payload = line(value, self.name, self.topic)
            if not valid_text(payload):
                self.status(f"Shorten the post by {len(payload.encode()) - 480} bytes to include your name or reply.", WARN)
                return
        else:
            payload = value
        display = Message("You", "Direct invitation shared") if invitation(value) else value
        if self.current == ALL and self.queue_public and (not self.peers or self.outbox):
            if self.queue_line(payload, display, self.draft_key()):
                self.compose.delete(0, "end")
            else:
                self.status("The queue is full. Your text is still in the editor.", WARN)
        elif self.transmit(self.current, payload, display):
            self.compose.delete(0, "end")
        else:
            self.status("Not sent. Wait for the intended recipient or try again.", WARN)

    def restore_draft(self, text, draft):
        if isinstance(text, Message):
            return
        if self.page in ("chat", "thread") and self.draft_key() == draft:
            if not self.compose.get():
                self.compose.insert(0, text)
        elif draft not in self.drafts:
            self.save_draft(draft, text)

    def receipt(self, tag, count, eligible):
        pending = self.pending.pop(tag, None)
        if not pending:
            return
        dest, text, draft, public = pending
        if int(count):
            if isinstance(text, Message):
                self.append(dest, text)
            else:
                self.accept(dest, self.me, public or text, mine=True)
            if self.current == dest and self.page in ("chat", "thread"):
                self.status(f"Queued for {count} of {eligible} direct peers. No read receipts.",
                            MINT if count == eligible else GOLD)
        else:
            if dest == ALL and public and self.queue_line(public, text, draft):
                return
            self.append(dest, "MeshTor", "Not sent. Peer unavailable or queue full.")
            self.restore_draft(text, draft)
            self.status("Not sent. Check the connection and try again.", WARN)

    def handle(self, fields):
        op = fields[0]
        if getattr(self, "failed", False) and op != "END":
            return
        if op == "READY":
            _, address, invite = fields
            if self.private and not self.session.accept(address, invite):
                self.failed = True
                self.session.close()
                if self.shelf.pending:
                    self.shelf.cancel("Private session changed. Download cancelled.")
                self.status("Private session changed. Reopen the room to continue.", WARN)
                if hasattr(self.link, "sock"):
                    with suppress(OSError):
                        self.link.sock.shutdown(socket.SHUT_RDWR)
                return
            self.me, self.invite = address, invite
            self.ready = None
            if self.private:
                self.reveal.config(state="normal")
                if self.bookmark:
                    self.bookmark.config(state="normal")
            self.draw()
        elif op == "PEERS":
            before = set(self.peers)
            self.peers = {s.split(":")[0]: s.endswith(":1") for s in fields[1].split()}
            self.schedule_flush()
            if self.private:
                if self.peers:
                    self.session.joined = True
                self.shelf.sync(set(self.peers) - before, self.peers)
            self.draw()
        elif op == "TX":
            self.receipt(*fields[1:])
        elif op == "IN":
            _, peer, direct, body = fields
            target = peer if direct == "1" else ALL
            if self.private:
                try:
                    msg = json.loads(body)
                    if not isinstance(msg, dict):
                        return
                    if msg.get("t") != "text":
                        if msg.get("t") in ("offer", "remove") or direct == "1":
                            self.shelf.receive(peer, msg)
                        return
                    body = msg.get("body")
                except (ValueError, RecursionError, TypeError):
                    return
            if valid_text(body):
                if direct in ("0", "1"):
                    self.accept(target, peer, body)
                elif not self.private and re.fullmatch(r"2:[0-9a-f]{16}", direct):
                    self.accept(ALL, peer, body, relay_id=direct[2:])
        elif op == "INVALID":
            self.failed = True
            self.status("The code failed its checksum. Reopen Private network and check the code.", WARN)
        elif op == "BUSY":
            self.status("Some messages were missed because the local queue filled.", GOLD)
        elif op == "END":
            self.me = self.invite = ""
            for dest, text, draft, public in self.pending.values():
                if not (dest == ALL and public and self.queue_line(public, text, draft)):
                    self.restore_draft(text, draft)
            self.pending.clear()
            self.peers.clear()
            self.draw()
            self.count.configure(text="Offline", fg=WARN)
            if self.private:
                self.shelf.sync(set(), {})
                self.reveal.configure(state="disabled")
                if self.bookmark:
                    self.bookmark.config(state="disabled")
            if not getattr(self, "failed", False):
                if self.private and not self.session.address:
                    self.status("Room unavailable. Check Tor and the four-room limit, then try again.", WARN)
                else:
                    message = ("Rejoining your private room. Keep this window open." if self.private
                               else "Waiting for the local service. Retrying automatically.")
                    self.status(message, WARN)
                    if self.retry_job is None:
                        self.retry_job = self.root.after(4000, self.retry)

    def retry(self):
        self.retry_job = None
        if not getattr(self, "failed", False):
            self.link = Link(self.session.command() if self.private else "DESK", self.notify)

    def pump(self, *_):
        # Linux Tk wakes immediately on incoming data. Pause the handler during
        # a burst, so another readable event can't starve mouse and key events.
        self.root.deletefilehandler(self.wake)
        with suppress(BlockingIOError):
            self.wake.recv(4096)
        deadline = time.monotonic() + .004
        try:
            for _ in range(40):
                try:
                    event = self.link.lines.get_nowait()
                except queue.Empty:
                    break
                self.handle(event)
                if time.monotonic() >= deadline:
                    break
            if self.private:
                count = len(self.shelf.offers)
                if count != getattr(self, "shown_files", None):
                    self.shown_files = count
                    self.files_button.configure(text=f"Files  {count}")
        except (UnicodeError, ValueError, KeyError, TypeError, tk.TclError):
            self.status("Skipped an invalid message.", WARN)
        finally:
            if self.link.lines.empty():
                self.root.createfilehandler(self.wake, tk.READABLE, self.pump)
            else:
                self.root.after(2, self.pump)

    def send_event(self, dest, event):
        return self.transmit(dest, json.dumps(event, separators=(",", ":")))

    def file_notice(self, msg):
        self.status(msg, GOLD)
        if self.files_window and self.files_window.winfo_exists():
            self.file_status.configure(text=msg)

    def files(self):
        if self.files_window and self.files_window.winfo_exists():
            self.files_window.lift()
            return
        w = self.files_window = tk.Toplevel(self.root)
        init(w, "Private files", 728, 466, "files")
        panel = box(w, padx=18, pady=14)
        panel.pack(fill="both", expand=True)
        label(panel, "Shared files", TEXT, 17, True).pack(fill="x")
        label(panel, "Keep shared files unchanged and the room open. Large files are read from disk as needed. "
              "Recipients can keep their copies. In TFC mode both peers can offer a fast minute in Config.",
              DIM, 9, wraplength=654).pack(fill="x", pady=6)
        rows = tk.Listbox(panel, bg=PANEL, fg=TEXT, selectbackground=LINE, selectforeground=MINT,
                          highlightthickness=0, relief="flat", exportselection=False, height=9)
        rows.pack(fill="both", expand=True)
        keys = []
        footer = box(panel)
        footer.pack(fill="x", pady=6)
        self.file_status = label(panel, "Up to 12 files · 1 GiB each · Open only files you trust.", DIM, 9, wraplength=660)
        self.file_status.pack(fill="x")
        progress = label(panel, "", MINT, 9)
        progress.pack(fill="x")

        def update():
            if not w.winfo_exists():
                return
            entries = [(("mine", fid), "Sharing · " + ("Room" if to == ALL else short(to)), info)
                       for fid, (to, _, info) in self.shelf.local.items()]
            entries.extend((k, "From " + short(k[0]), info) for k, info in self.shelf.offers.items())
            current = [k for k, _, _ in entries]
            if current != keys:
                keys[:] = current
                rows.delete(0, "end")
                for _, who, info in entries:
                    rows.insert("end", f"  {who}    ·    {format_size(info['size'])}    ·    {info['name']}")
            p = self.shelf.pending
            if p:
                rate = p["received"] / 1024 / max(.01, time.monotonic() - p["started"])
                state = "Waiting for peer" if p["paused"] else f"Receiving · {rate:.1f} KiB/s average"
                progress.config(text=f"{state} · {100 * p['received'] // p['meta']['size']}%")
            else:
                progress.config(text="No active download")
            w.after(400, update)

        def offer():
            dest = self.current
            audience = "everyone in this private room, including later arrivals" if dest == ALL else "peer " + short(dest)
            names = filedialog.askopenfilenames(parent=w, title="Select files to host")
            if not names or not messagebox.askyesno("Share selected files",
                    f"Allow {audience} to download {len(names)} selected file(s) while you host them?", parent=w):
                return
            def prepare():
                for path in names:
                    yield from self.shelf.publish_steps(path, dest)
            steps = prepare()
            def step():
                try:
                    amount = next(steps)
                except StopIteration:
                    self.file_notice("Sharing with " + audience + ".")
                except (ValueError, OSError) as error:
                    self.file_notice(str(error))
                else:
                    self.file_notice("Checking selected file · " + format_size(amount))
                    self.root.after(1, step)
            step()

        def selected():
            choice = rows.curselection()
            return keys[choice[0]] if choice else None

        def save():
            key = selected()
            if key not in self.shelf.offers:
                self.file_notice("Choose an available file from another peer.")
                return
            name = self.shelf.offers[key]["name"]
            target = filedialog.asksaveasfilename(parent=w, initialfile=name,
                     initialdir=str(Path.home() / "Downloads"), title="Save as a new file")
            if target:
                try:
                    self.shelf.request(key, target)
                    self.file_notice("Receiving a private copy. Do not run untrusted downloads.")
                except (OSError, ValueError) as error:
                    self.file_notice(str(error))

        def stop():
            key = selected()
            if key and key[0] == "mine" and key[1] in self.shelf.local:
                self.shelf.unshare(key[1])
                self.file_notice("No longer sharing this file.")
            else:
                self.file_notice("Select one of your own shared files first.")

        button(footer, "Host files…", offer, True).pack(side="left")
        button(footer, "Save copy…", save).pack(side="left", padx=6)
        button(footer, "Stop sharing", stop).pack(side="left")
        button(footer, "Cancel transfer", lambda: self.shelf.cancel("Transfer cancelled.")).pack(side="right")
        update()


if __name__ == "__main__":
    friends = sys.argv[1:] == ["friends"]
    root = tk.Tk(className="MeshFriends" if friends else "MeshChat")
    if friends:
        chooser(root)
    else:
        Chat(root)
    root.mainloop()
