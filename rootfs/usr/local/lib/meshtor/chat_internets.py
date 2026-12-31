"""Opt-in access to the same local Internet directory used by MeshTor Web."""
import http.client
import json
import queue
import re
import threading
from tkinter import messagebox

from desk import DIM, GOLD, MINT, TEXT, WARN, box, button, field, init, label, launch, tk
import pages
from discussions import Message
from shelf import ALL


def request(action, port=9173, **data):
    # Fixed loopback endpoint, no proxy settings, redirects or command line secrets.
    def fetch(method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
        try:
            conn.request(method, path, body, headers or {})
            reply = conn.getresponse()
            if reply.status not in (200, 400):
                raise ValueError
            return reply.read(256 * 1024)
        finally:
            conn.close()

    key = re.search(rb'name="request-key" content="([A-Za-z0-9_-]+)"', fetch("GET", "/"))
    if not key:
        raise ValueError
    result = json.loads(fetch("POST", "/api", json.dumps(dict(action=action, **data)), {
        "Origin": f"http://127.0.0.1:{port}", "X-MeshTor": key[1].decode(),
        "Content-Type": "application/json"}))
    if not isinstance(result, dict):
        raise ValueError
    if "error" in result:
        raise pages.Problem(result["error"])
    if action == "chat-directory" and result.get("mode") != "global":
        raise pages.Problem("Discovery is available only on Global.")
    return result


def invitation(token):
    if token.startswith("mt1.t"):
        try:
            return pages.details(token)
        except ValueError:
            pass
    return None


class Internets:
    def __init__(self, chat):
        self.chat = chat
        self.root = chat.root
        self.snapshot = None
        self.loading = self.busy = False

    def run(self, action, done, *, refresh=False, **data):
        # One read and one user action at most, even if the local service stalls.
        flag = "loading" if refresh else "busy"
        if getattr(self, flag):
            if not refresh:
                self.chat.status("Waiting for MeshTor Web…", GOLD)
            return
        setattr(self, flag, True)
        results = queue.SimpleQueue()

        def worker():
            try:
                results.put(request(action, **data))
            except pages.Problem as error:
                results.put(str(error))
            except (OSError, ValueError, http.client.HTTPException):
                results.put("Internet directory unavailable. Try again in a moment.")

        def check():
            try:
                result = results.get_nowait()
            except queue.Empty:
                self.root.after(30, check)
                return
            setattr(self, flag, False)
            if isinstance(result, str):
                if refresh:
                    self.snapshot = None
                    if self.chat.page != "internets":
                        return
                    self.chat.refresh_feed()
                self.chat.status(result, WARN)
            else:
                done(result)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(15, check)

    def refresh(self):
        def show(state):
            changed = state != self.snapshot
            self.snapshot = state
            if self.chat.page == "internets":
                if changed:
                    self.chat.refresh_feed()
                self.chat.status("Listings expire when hosts stop advertising. Select one to review.", DIM)
        self.run("chat-directory", show, refresh=True)

    def share_listing(self):
        state = self.snapshot
        if not state or not state["listed"]:
            return
        if messagebox.askyesno("Reach more peers",
                "Send this public listing one link farther?\n\n"
                "Your peers can forward the signed title and public invitation to their neighbors. "
                "The listing expires in about 75 seconds. Anyone with a copy can use or share it. "
                "An open Internet needs no passphrase.", parent=self.root, default="no"):
            self.run("share-listing", lambda _: self.chat.status(
                "Requested wider discovery for 75 seconds. Delivery depends on connected peers.", MINT),
                id=state["active"], generation=state["generation"])

    def share(self):
        peer, link = self.chat.current, self.chat.link
        if peer == ALL or not self.chat.peers.get(peer) or self.chat.private:
            return

        def confirm(state):
            active = next((r for r in state["records"] if r["id"] == state["active"] and r["owner"]), None)
            if not active:
                self.chat.status("Open an Internet you own in MeshTor Web first.", GOLD)
                return
            if self.chat.current != peer or self.chat.link != link:
                return
            if messagebox.askyesno("Send a direct invitation",
                    f"Invite this peer to {active['name']}?\n\n{peer}\n\n"
                    "Compare the full address first. The recipient can forward the invitation. "
                    "Exchange any passphrase separately.", parent=self.root, default="no"):
                self.run("invite", lambda result: send(result, active), generation=state["generation"])

        def send(result, active):
            token = result.get("token", "")
            info = invitation(token)
            if (not info or info["id"] != active["id"] or self.chat.link != link
                    or self.chat.current != peer or not self.chat.peers.get(peer)):
                self.chat.status("Recipient or Internet changed. Invitation cancelled.", WARN)
                return
            message = Message("You", "Invitation for " + active["name"])
            if self.chat.transmit(peer, token, message):
                self.chat.status("Queueing a direct invitation…", MINT)
        self.run("chat-directory", confirm)

    def review(self, key=None, token="", sender=""):
        # Resolve again on selection. The chat text is never proof of a listing.
        def resolve(state):
            active = state["active"]
            owned = next((r for r in state["records"] if r["id"] == key), None)
            listing = next((r for r in state["directory"] if r["id"] == key), None)
            if owned and active == key:
                launch("web")
                return
            if owned:
                row, action, args = owned, "switch", dict(id=key)
            elif token:
                row, action, args = dict(info, name="Direct invitation"), "join", dict(token=token)
            elif listing:
                row, action, args = listing, "join", dict(id=key)
            else:
                self.chat.status("Listing unavailable on this link. Ask the host for a direct invitation.", GOLD)
                return
            self.confirm_join(row, state["generation"], action, args, sender)

        if token:
            info = invitation(token)
            if not info or not sender:
                return
            key = info["id"]
        self.run("chat-directory", resolve)

    def confirm_join(self, row, generation, action, args, sender):
        join = action == "join"
        w = tk.Toplevel(self.root)
        init(w, "Review Internet", 548, 392)
        w.transient(self.root)
        panel = box(w, padx=22, pady=16)
        panel.pack(fill="both", expand=True)
        label(panel, "JOIN INTERNET" if join else "SWITCH INTERNET", MINT, 9, True).pack(fill="x")
        label(panel, row["name"], TEXT, 15, True, wraplength=488).pack(fill="x", pady=(4, 8))
        label(panel, "Owner ID   " + row["id"], TEXT, 10).pack(fill="x")
        if sender:
            label(panel, "From   " + sender, DIM, 9, wraplength=490).pack(fill="x")
        label(panel, "Verify the owner ID separately. Switching affects the whole desktop, "
              "ends the current hosting session and may close web pages. Global chat stays open.",
              GOLD, 10, wraplength=482).pack(fill="x", pady=10)
        password = None
        if join and row["locked"]:
            label(panel, "Internet passphrase", DIM).pack(fill="x")
            password = field(panel, show="•", exportselection=False)
            password.pack(fill="x", ipady=6, pady=4)
            password.focus_set()

        def switched(_):
            self.snapshot = None
            self.chat.status("Internet switched. Check the owner signature in Web.", MINT)
            if self.chat.page == "internets":
                self.refresh()
            launch("web")

        def apply():
            if password:
                args["password"] = password.get()
            w.destroy()
            self.chat.status("Contacting the local Internet service…", GOLD)
            self.run(action, switched, generation=generation, **args)

        bar = box(panel)
        bar.pack(side="bottom", fill="x")
        button(bar, "Join and open" if join else "Switch and open", apply, True).pack(side="right")
        cancel = button(bar, "Cancel", w.destroy)
        cancel.pack(side="right", padx=8)
        if not password:
            cancel.focus_set()
        w.bind("<Escape>", lambda _: w.destroy())
        w.grab_set()
