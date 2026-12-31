"""Disposable guest probe. Only fixed test actions, never export content or credentials."""
import os
from pathlib import Path
import re
import sys
import time
import tty

LIB = Path("/usr/local/lib/meshtor")
sys.path.insert(0, str(LIB))


def role():
    flags = Path("/proc/cmdline").read_text().split()
    machine = next((f.split("=")[1] for f in flags if f.startswith("mtchat=")), "")
    if (machine not in ("A", "B", "C") or Path("/etc/meshtor-installed").exists()
            or "boot=live" not in flags or "meshtor.chat-test" not in flags):
        raise SystemExit("Requires a disposable chat test VM")
    return machine


def launch(machine):
    if not re.fullmatch("chat-[0-9a-f]{32}", os.environ.get("MT_LAB", "")):
        raise SystemExit("No isolated test group")
    if machine != "B":
        os.environ["MT_TEST_LEAF"] = "1"
    os.execl(LIB / "live", "live")


def controls(widget):
    for w in widget.winfo_children():
        yield w
        yield from controls(w)


def trial(machine):
    import chat
    from chat_internets import request
    from tkinter import Tk, Toplevel, Entry, Button, messagebox
    fd = os.open("/dev/ttyS1", os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
    tty.setraw(fd)

    def report(event, *counts):
        os.write(fd, (" ".join(map(str, ("TEST", event, *counts))) + "\n").encode())

    def error(kind, _, tb):
        while tb.tb_next:
            tb = tb.tb_next
        report("error", kind.__name__, Path(tb.tb_frame.f_code.co_filename).name, tb.tb_lineno)

    report("boot")
    root = Tk(className="MeshChat")
    root.report_callback_exception = error
    c = chat.Chat(root)
    c.name = "Guest" + machine
    room = None
    previous = {}
    seen = set()
    pwd = "disposable trial passphrase"
    title = "Tor field notes"
    secret_title = "Private workshop"
    post = "Which trail is open today?"
    other_post = "Is anyone meeting at the trailhead?"
    other_reply = "I can meet you there at noon."
    answers = {"A": "The ridge path is open.", "C": "The river path is open.", "B": "Thanks for both reports."}

    def mark(event, *values):
        if previous.get(event) != values:
            previous[event] = values
            report(event, *values)

    def once(event):
        if event not in seen:
            seen.add(event)
            report(event)

    def address(name):
        return next(p for p in c.peers if c.discussions.names.get(p) == "Guest" + name)

    def thread():
        return next(k for k, t in c.discussions.topics.items() if t.first.body == post)

    def send(window, body):
        assert window.compose.get() == "" and window.sendbtn["state"] == "normal"
        window.compose.insert(0, body)
        window.sendbtn.invoke()

    def change(action, **fields):
        return request(action, generation=request("chat-directory")["generation"], **fields)

    def yes(title, message, **kw):
        assert machine == "B" and address("A") in message
        report("confirmed")
        return True

    # Auto-answer the native confirmation only for our named, isolated peers.
    messagebox.askyesno = yes

    def review(password=None, cancel=False):
        w = next(x for x in root.winfo_children() if isinstance(x, Toplevel) and x.title() == "Review Internet")
        if password is not None:
            next(x for x in controls(w) if isinstance(x, Entry)).insert(0, password)
        label = "Cancel" if cancel else "Join and open"
        next(x for x in controls(w) if isinstance(x, Button) and x["text"] == label).invoke()

    def act(key):
        nonlocal room
        if key == "p" and machine in "AC":
            c.select("*")
            send(c, post if machine == "A" else other_post)
        elif key == "q" and machine == "A":
            c.open_thread(next(k for k, t in c.discussions.topics.items() if t.first.body == other_post))
            send(c, other_reply)
        elif key == "r":
            c.open_thread(thread())
            send(c, answers[machine])
        elif key == "t":
            c.open_thread(thread())
            root.lift()
        elif key == "a" and machine == "A":
            change("create", title=title, listed=True, color="mint")
            change("put", name="field.mesh", label="Trail report", body="Verified reading 01")
        elif key == "d":
            c.browse("internets")
            root.lift()
        elif key == "v" and machine == "C":
            state = c.internets.snapshot
            assert len(state["directory"]) == 1 and state["directory"][0]["via"]
            assert len(c.feed.rows) == 1 and c.feed.rows[0][1] == title
            c.feed.open()
        elif key == "j" and machine == "C":
            review()
        elif key == "u" and machine == "A":
            change("put", name="field.mesh", label="Trail report", body="Verified reading 02")
        elif key == "b" and machine == "B":
            change("create", title=secret_title, listed=False, password=pwd, color="sky")
        elif key == "i" and machine == "B":
            c.select(address("A"))
            c.action.invoke()
        elif key == "o" and machine == "A":
            c.select(address("B"))
            root.lift()
            msg = next(m for m in c.visible if m.invitation)
            assert msg.peer == address("B") and msg.invitation not in c.text.get("1.0", "end")
            c.internets.review(token=msg.invitation, sender=msg.peer)
        elif key == "x" and machine == "A":
            review(cancel=True)
        elif key == "w" and machine == "A":
            review("disposable wrong passphrase")
        elif key == "k" and machine == "A":
            review(pwd)
        elif key == "h" and machine in ("A", "B"):
            mode = "NEW"
            if machine == "A":
                mode = "JOIN " + next(m.body for m in c.logs[address("B")] if re.fullmatch(
                    r"(?:[A-Z2-7]{5}-){5}[A-Z2-7]{4}", m.body))
            # The probe owns two windows in one interpreter, unlike independent
            # desktop processes. Register both file descriptors with that loop.
            parent = Toplevel(root)
            parent.createfilehandler = root.createfilehandler
            parent.deletefilehandler = root.deletefilehandler
            parent.report_callback_exception = error
            room = chat.Chat(parent, mode)
        elif key == "g" and machine == "B":
            c.select(address("A"))
            assert room.invite
            send(c, room.invite)
        elif key == "m" and room:
            send(room, "Private hello from " + machine)
        else:
            raise ValueError("Invalid action")
        report("action", key)

    def poll():
        state = request("state")
        mark("links", int(bool(c.me)), len(c.peers), sum(c.peers.values()), state["globalPeers"])
        mark("room", int(state["ready"]), state["peers"])
        directory = state["directory"]
        mark("list", len(directory), sum(int(row.get("via", False)) for row in directory))
        mark("review", int(any(isinstance(x, Toplevel) and x.title() == "Review Internet"
                               for x in root.winfo_children())))
        mark("direct", sum(len(log) for k, log in c.logs.items() if k != "*"))
        if c.page == "internets" and c.internets.snapshot:
            mark("shown", len(c.feed.rows), int(c.feed.wider.winfo_ismapped()))
        if "Incorrect passphrase" in c.hint["text"]:
            assert state["active"] != "global" and state["owner"]
            once("wrong-rejected")
        for m in c.logs.get("*", ()):
            assert not m.invitation and not chat.CREDENTIAL.search(m.body) and m.author != "MeshTor"
        def validate(m, origin):
            if machine == origin:
                assert m.author == "You" and not m.peer and not m.relayed
            elif set((machine, origin)) == {"A", "C"}:
                assert m.relayed and not m.peer and m.author.startswith("Guest" + origin + " ")
                assert "via mesh" in m.author and "Guest" + origin not in c.discussions.names.values()
            else:
                assert not m.relayed and m.peer == address(origin)

        public = [m.body for m in c.logs.get("*", ())]
        assert len(public) == len(set(public))
        for topic in c.discussions.topics.values():
            if topic.first.body == post:
                validate(topic.first, "A")
                once("question")
                for m in topic.replies:
                    for name, value in answers.items():
                        if value == m.body:
                            validate(m, name)
                            once("answer-" + name)
            if topic.first.body == other_post:
                validate(topic.first, "C")
                once("question-C")
                for m in topic.replies:
                    if m.body == other_reply:
                        validate(m, "A")
                        once("followup-A")
        if machine == "A" and "GuestB" in c.discussions.names.values():
            author = address("B")
            for m in c.logs.get(author, ()):
                if m.invitation:
                    once("invite")
                if re.fullmatch(r"(?:[A-Z2-7]{5}-){5}[A-Z2-7]{4}", m.body):
                    once("code")
        if state["doc"] and not state["owner"] and state["active"] != "global":
            doc = state["doc"]
            if doc["title"] == title:
                assert machine == "C"
                page = doc["pages"]["field.mesh"]
                for revision in ("01", "02"):
                    if page["body"] == "Verified reading " + revision:
                        once("signed-" + revision)
            if doc["title"] == secret_title:
                assert machine == "A" and state["locked"]
                once("private-signed")
        if room:
            mark("friends", int(bool(room.invite)), len(room.peers))
            for m in room.logs.get("*", ()):
                other = "A" if machine == "B" else "B"
                if m.peer and m.body == "Private hello from " + other:
                    once("friends-received")

    def tick():
        try:
            try:
                key = os.read(fd, 1)
            except BlockingIOError:
                key = None
            if key:
                act(key.decode("ascii"))
            poll()
        except OSError:
            mark("waiting", 1)
        except Exception:
            error(*sys.exc_info())
        root.after(350, tick)
    root.after(500, tick)
    root.mainloop()


if __name__ == "__main__":
    if sys.argv[1:] == ["launch"]:
        launch(role())
    elif sys.argv[1:] == ["observe"]:
        trial(role())
