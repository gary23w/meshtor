"""Chat client for a single in-memory public or private MeshTor network."""
import collections
import json
import queue
import socket
import sys
import threading
import time
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import *
from shelf import Shelf, ALL
import networks

CONTROL = "/run/meshtor/control"


def valid_text(value):
    return (isinstance(value, str) and value.strip() and len(value.encode()) <= 480
            and all(unicodedata.category(c)[0] != "C" for c in value))


def short(addr):
    return addr[2:12]


def format_size(size):
    return f"{size / 1048576:.1f} MiB" if size >= 1048576 else f"{max(1, (size + 1023) // 1024)} KiB"


class Link:
    def __init__(self, command):
        self.lines = queue.Queue(maxsize=200)
        self.outgoing = queue.Queue(maxsize=64)
        self.sock = socket.socket(socket.AF_UNIX)
        threading.Thread(target=self.read, args=(command,), daemon=True).start()

    def read(self, command):
        try:
            self.sock.connect(CONTROL)
            self.sock.sendall(command.encode() + b"\n")
            threading.Thread(target=self.write, daemon=True).start()
            with self.sock.makefile("rb") as f:
                while True:
                    raw = f.readline(50000)
                    if not raw or not raw.endswith(b"\n"):
                        break
                    self.lines.put(raw.decode().rstrip("\n").split("\t"))
        except (OSError, UnicodeError):
            pass
        finally:
            self.lines.put(["END"])

    def write(self):
        try:
            while True:
                self.sock.sendall(self.outgoing.get())
        except OSError:
            return


def chooser(root):
    init(root, "MeshTor · Private network", 570, 476)
    view = box(root, padx=30, pady=24)
    view.pack(fill="both", expand=True)
    heading = box(view)
    heading.pack(fill="x")
    label(heading, "PRIVATE NETWORK", MINT, 10, True).pack(side="left")
    if networks.available():
        saved = button(heading, "Saved networks", lambda: bookmarks())
        saved.configure(pady=4)
        saved.pack(side="right")
    label(view, "Bring your people together", TEXT, 20, True).pack(fill="x", pady=(5, 10))
    label(view, "Start a private room for messaging and sharing files. Give the code "
          "only to people you trust. Anyone with it can join or host.", DIM,
          wraplength=484).pack(fill="x")
    button(view, "Create a private network", lambda: enter("NEW"), True).pack(fill="x", pady=18)
    label(view, "Have a code?", TEXT, 12, True).pack(fill="x")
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
        init(w, "MeshTor · Saved networks", 514, 376)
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
        init(root, "MeshTor · " + self.room_name, 934, 600)
        root.minsize(740, 460)
        self.me = self.invite = ""
        self.peers = {}
        self.unread = set()
        self.logs = collections.OrderedDict()
        self.pending = {}
        self.seq = 0
        self.current = ALL
        self.files_window = None
        if self.private:
            self.shelf = Shelf(self.send_event, self.file_notice)
        self.left = box(root, PANEL, width=226, padx=15, pady=16)
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)
        label(self.left, "MESHTOR · CHAT", MINT, 10, True).pack(fill="x")
        self.count = label(self.left, "Starting…", DIM)
        self.count.pack(fill="x", pady=(6, 18))
        self.group = button(self.left, self.room_name, lambda: self.select(ALL))
        self.group.pack(fill="x")
        label(self.left, "DIRECT MESSAGES", DIM, 9, True).pack(fill="x", pady=(20, 4))
        self.neighbors = box(self.left)
        self.neighbors.pack(fill="x")
        self.identity = button(self.left, "My identity", self.show_id)
        self.identity.pack(side="bottom", fill="x")
        if self.private:
            self.bookmark = None
            if networks.available():
                self.bookmark = button(self.left, "Save network", self.save_network, state="disabled")
                self.bookmark.pack(side="bottom", fill="x", pady=(0, 6))
            self.reveal = button(self.left, "Network code", self.show_code)
            self.reveal.pack(side="bottom", fill="x", pady=6)
            self.reveal.configure(state="disabled")
        else:
            button(self.left, "Private network   +", lambda: launch("friends")).pack(side="bottom", fill="x", pady=6)
        self.main = box(root, padx=18, pady=14)
        self.main.pack(side="left", fill="both", expand=True)
        bar = box(self.main)
        bar.pack(fill="x")
        self.title = label(bar, self.room_name, TEXT, 17, True)
        self.title.pack(side="left")
        if self.private:
            self.files_button = button(bar, "Files", self.files)
            self.files_button.pack(side="right")
        else:
            button(bar, "Create or join a room", lambda: launch("friends")).pack(side="right")
        self.note = label(self.main, "", DIM, 9, wraplength=570)
        self.note.pack(fill="x", pady=(5, 9))
        bottom = box(self.main)
        bottom.pack(fill="x", side="bottom", pady=(5, 0))
        self.sendbtn = button(bottom, "Send", self.send_text, True)
        self.sendbtn.pack(side="right", padx=(8, 0))
        self.compose = field(bottom)
        self.compose.pack(side="left", fill="x", expand=True, ipady=9)
        self.compose.bind("<Return>", lambda _e: self.send_text())
        self.hint = label(self.main, "Opening a local MeshTor connection…", GOLD, 9, wraplength=570)
        self.hint.pack(side="bottom", fill="x", pady=5)
        self.text = tk.Text(self.main, bg=BG, fg=TEXT, wrap="word",
                            bd=0, padx=15, pady=10, highlightthickness=0,
                            font=(FONT, 11), spacing3=6, state="disabled")
        self.text.pack(fill="both", expand=True)
        for name, color in [("You", MINT), ("Peer", BLUE), ("MeshTor", GOLD)]:
            self.text.tag_configure(name, foreground=color, font=(FONT, 9, "bold"))
        self.link = Link("ROOM\n" + mode if self.private else "DESK")
        self.draw()
        self.compose.focus_set()
        self.root.after(32, self.pump)

    def show_id(self):
        if self.me:
            msg = "Your session address\n" + self.me
            if self.current != ALL:
                msg += "\n\nSelected peer\n" + self.current
            messagebox.showinfo("Session addresses", msg + "\n\nCompare full addresses through a trusted channel. Short labels are for navigation only.", parent=self.root)

    def save_network(self):
        w = tk.Toplevel(self.root)
        init(w, "MeshTor · Save network", 520, 290)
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
            self.status("Saved. Open Private network → Saved networks to return.", MINT)

        bar = box(panel)
        bar.pack(side="bottom", fill="x")
        button(bar, "Save network", save, True).pack(side="right")
        button(bar, "Cancel", w.destroy).pack(side="right", padx=8)
        name.bind("<Return>", lambda _e: save())
        name.focus_set()
        w.grab_set()

    def show_code(self):
        w = tk.Toplevel(self.root)
        init(w, "Private network code", 536, 234)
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

    def draw(self):
        total = len(self.peers)
        if self.me:
            self.count.configure(text=f"●   {total} connected" if total else "○   Looking for peers",
                                 fg=MINT if total else GOLD)
        rows = [(peer, self.peers[peer], peer in self.unread, self.current == peer)
                for peer in sorted(self.peers)]
        if rows != getattr(self, "shown_peers", None):
            self.shown_peers = rows
            for item in self.neighbors.winfo_children():
                item.destroy()
            for peer, supported, unread, selected in rows:
                name = short(peer) + ("   •" if unread else "")
                btn = button(self.neighbors, name if supported else name + "   v1",
                             lambda p=peer: self.select(p), selected, anchor="w")
                btn.config(pady=4, state="normal" if supported else "disabled")
                btn.pack(fill="x", pady=1)
            if not total:
                label(self.neighbors, "Peers appear here when a link is ready.", DIM, 9, wraplength=180).pack(fill="x")
        self.group.configure(bg=MINT if self.current == ALL else TILE,
                             fg=BG if self.current == ALL else TEXT,
                             text=self.room_name + ("    •" if ALL in self.unread else ""))
        if self.current != ALL:
            title = "Direct · " + short(self.current)
            note = "Only this connected peer receives your messages. Check the full address under My identity."
        elif self.private:
            title = self.room_name + (" · Host" if self.host else "")
            note = "All connected members can read this room. Anyone with the network code can join."
        else:
            title = self.room_name
            note = "Anyone can join. Messages go to all direct peers. Choose a peer on the left for a direct message."
        self.title.configure(text=title)
        self.note.configure(text=note)
        ready = bool(total) if self.current == ALL else self.peers.get(self.current, False)
        self.sendbtn.configure(state="normal" if ready else "disabled")
        if not ready and self.me:
            msg = "Peer left. This draft will not be sent elsewhere."
            if self.current == ALL:
                msg = "No peers yet. Sending is paused until someone connects."
                if self.host:
                    msg = "Use Network code to invite someone. Sending starts when a peer connects."
            self.status(msg, GOLD)
        elif ready:
            self.status("Connected   •   Messages stay in this window until you close it.", MINT)

    def status(self, text, color=DIM):
        self.hint.config(text=text, fg=color)

    def select(self, destination):
        if destination != self.current and self.compose.get():
            if not messagebox.askyesno("Change conversation", "Discard the current draft and change recipients?", parent=self.root):
                return
            self.compose.delete(0, "end")
        self.current = destination
        self.unread.discard(destination)
        self.draw()
        self.render()
        self.compose.focus_set()

    def append(self, dest, name, body):
        if dest not in self.logs:
            self.logs[dest] = collections.deque(maxlen=150)
        history = self.logs[dest]
        expired = history[0] if len(history) == history.maxlen else None
        history.append((time.strftime("%H:%M"), name, body))
        self.logs.move_to_end(dest)
        while len(self.logs) > 12:
            old = next(k for k in self.logs if k not in (ALL, self.current))
            self.logs.pop(old)
        if dest == self.current:
            # Preserve selection and scroll position when reading older messages.
            follow = self.text.yview()[1] >= .999 or name == "You"
            self.text.config(state="normal")
            try:
                if expired:
                    # One header, the body and a blank line.
                    lines = 3 + expired[2].count("\n")
                    self.text.delete("1.0", f"{lines + 1}.0")
                self.insert_message(*history[-1])
            finally:
                self.text.config(state="disabled")
            if follow:
                self.text.see("end")
        elif dest not in self.unread:
            self.unread.add(dest)
            self.draw()

    def insert_message(self, stamp, author, body):
        tag = author if author in ("You", "MeshTor") else "Peer"
        self.text.insert("end", f"{author}     {stamp}\n", (tag,), body + "\n\n", ())

    def render(self):
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        for message in self.logs.get(self.current, ()):
            self.insert_message(*message)
        self.text.config(state="disabled")
        self.text.see("end")

    def transmit(self, destination, payload, display=None):
        if not self.peers or (destination != ALL and not self.peers.get(destination)):
            return False
        self.seq += 1
        tag = str(self.seq)
        try:
            self.link.outgoing.put_nowait(f"{tag}\t{destination}\t{payload}\n".encode())
        except queue.Full:
            self.status("Local queue full. Try again.", WARN)
            return False
        if display is not None:
            self.pending[tag] = (destination, display)
        return True

    def send_text(self):
        value = self.compose.get()
        if not valid_text(value):
            self.status("Use a single line, up to 480 UTF-8 bytes.", WARN)
            return
        payload = json.dumps({"t": "text", "body": value}) if self.private else value
        if self.transmit(self.current, payload, value):
            self.compose.delete(0, "end")
        else:
            self.status("Not sent. Wait for the intended recipient to connect.", WARN)

    def handle(self, fields):
        op = fields[0]
        if op == "READY":
            _, self.me, self.invite = fields
            if self.private:
                self.reveal.config(state="normal")
                if self.bookmark:
                    self.bookmark.config(state="normal")
            self.draw()
        elif op == "PEERS":
            before = set(self.peers)
            self.peers = {s.split(":")[0]: s.endswith(":1") for s in fields[1].split()}
            self.unread.intersection_update(set(self.peers) | {ALL})
            if self.private:
                self.shelf.sync(set(self.peers) - before, self.peers)
            self.draw()
        elif op == "TX":
            _, tag, count, eligible = fields
            pending = self.pending.pop(tag, None)
            if not pending:
                return
            dest, text = pending
            if int(count):
                self.append(dest, "You", text)
                self.status(f"Queued for {count} of {eligible} peers. No read receipts.",
                            MINT if count == eligible else GOLD)
            else:
                self.append(dest, "MeshTor", "Not sent. Peer unavailable or queue full.")
                if self.current == dest and not self.compose.get():
                    self.compose.insert(0, text)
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
                self.append(target, short(peer), body)
        elif op == "INVALID":
            self.failed = True
            self.status("The code failed its checksum. Reopen Private network and check the code.", WARN)
        elif op == "BUSY":
            self.status("Some messages were missed because the local queue filled.", GOLD)
        elif op == "END":
            self.me = self.invite = ""
            self.peers.clear()
            self.draw()
            self.count.configure(text="●   Offline", fg=WARN)
            if self.private:
                self.shelf.sync(set(), {})
                self.reveal.configure(state="disabled")
                if self.bookmark:
                    self.bookmark.config(state="disabled")
            if not getattr(self, "failed", False):
                if not self.private:
                    self.status("Waiting for MeshTor. Retrying automatically.", WARN)
                    self.root.after(4000, self.retry)
                else:
                    self.status("Room disconnected. Check Tor, then reopen Private network. Up to four rooms at once.", WARN)

    def retry(self):
        self.link = Link("DESK")

    def pump(self):
        # Yield to Tk input during bursts, even when messages keep arriving.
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
                self.shelf.expire()
                count = len(self.shelf.offers)
                if count != getattr(self, "shown_files", None):
                    self.shown_files = count
                    self.files_button.configure(text=f"Files  {count}")
        except (UnicodeError, ValueError, KeyError, TypeError, tk.TclError):
            self.status("Skipped an invalid message.", WARN)
        finally:
            self.root.after(32 if self.link.lines.empty() else 4, self.pump)

    def send_event(self, dest, event):
        self.transmit(dest, json.dumps(event, separators=(",", ":")))

    def file_notice(self, msg):
        self.status(msg, GOLD)
        if self.files_window and self.files_window.winfo_exists():
            self.file_status.configure(text=msg)

    def files(self):
        if self.files_window and self.files_window.winfo_exists():
            self.files_window.lift()
            return
        w = self.files_window = tk.Toplevel(self.root)
        init(w, "MeshTor · Private files", 728, 466)
        panel = box(w, padx=18, pady=14)
        panel.pack(fill="both", expand=True)
        label(panel, "Shared files", TEXT, 17, True).pack(fill="x")
        label(panel, "Host read-only copies in memory while this window’s room is open. "
              "Closing the room stops sharing. Recipients can keep downloads.",
              DIM, 9, wraplength=654).pack(fill="x", pady=6)
        rows = tk.Listbox(panel, bg=PANEL, fg=TEXT, selectbackground=LINE, selectforeground=MINT,
                          highlightthickness=0, relief="flat", exportselection=False, height=9)
        rows.pack(fill="both", expand=True)
        keys = []
        footer = box(panel)
        footer.pack(fill="x", pady=6)
        self.file_status = label(panel, "12 files maximum · 16 MiB total · Open only files you trust.", DIM, 9, wraplength=660)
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
                progress.config(text=f"Receiving   {100 * len(p['buf']) // p['meta']['size']}%")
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
            try:
                for path in names:
                    self.shelf.publish(path, dest)
                self.file_notice("Sharing with " + audience + ".")
            except (ValueError, OSError) as error:
                self.file_notice(str(error))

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
                except ValueError as error:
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
    root = tk.Tk(className="MeshChat")
    if sys.argv[1:] == ["friends"]:
        chooser(root)
    else:
        Chat(root)
    root.mainloop()
