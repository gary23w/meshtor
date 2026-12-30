"""Three disposable VMs only. Synthetic content over real private MeshTor rooms.

Build an instrumented test ISO with --make-fixture from the host (see guide).
This never handles browser, customer, account or public peer traffic. Pin the
fixture hashes out of band. No trust is placed in a peer's advertised content.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import select
import sys
import time

COUNT = 8
LIB = Path("/usr/local/lib/meshtor")
ROOT = LIB / "swarm-lab"
now = time.monotonic


def fixture(target):
    target.mkdir(mode=0o755)
    (target / "room").write_text(secrets.token_hex(16))
    hashes = []
    for i in range(COUNT):
        # CSS blocks with independent, noncompressible synthetic padding.
        css = f".tile{i}{{color:#{i+3:x}bddbe}}/*".encode() + secrets.token_hex(8179).encode() + b"*/"
        (target / f"{i}.css").write_bytes(css)
        hashes.append(hashlib.sha256(css).hexdigest())
    (target / "manifest").write_text(json.dumps(hashes))


def report(*fields):
    print("BTEST 0", *fields, flush=True)


class Trial:
    def __init__(self, role):
        from hub import Stream, CONTROL
        self.role = role
        self.until = now() + 225
        self.hashes = json.loads((ROOT / "manifest").read_text())
        self.have = {}
        self.providers = {}
        self.sent = 0
        self.next = 0
        self.stop = False
        if role == 1:
            for i in range(COUNT):
                self.have[i] = self.verify(i, (ROOT / f"{i}.css").read_bytes())
        self.room = Stream(CONTROL, "ROOM\n" + ("PUBLISH " if role == 1 else "VISIT ") +
                           (ROOT / "room").read_text().strip())

    def verify(self, i, block):
        if not 0 <= i < COUNT or hashlib.sha256(block).hexdigest() != self.hashes[i]:
            raise ValueError()
        return block

    def poll(self):
        if now() > self.until:
            raise TimeoutError()
        select.select([self.room.sock], [], [], .05)
        for peer, direct, payload in self.room.lines():
            if direct != "1":
                continue
            msg = payload.split(" ")
            if msg[0] == "have" and msg[1] in ("1", "2"):
                self.providers[int(msg[1])] = peer
            elif msg[0] == "get" and self.role in (1, 2) and len(self.have) == COUNT:
                for idx in msg[2:2 + COUNT]:
                    i = int(idx)
                    if self.sent >= 150 or i not in self.have:
                        continue
                    block = base64.b64encode(self.have[i]).decode("ascii")
                    self.room.post(peer, f"block {msg[1]} {i} {block}")
                    self.sent += 1
            elif msg[0] == "block":
                yield peer, msg
            elif msg[0] == "done":
                self.stop = True
        if self.role in (1, 2) and len(self.have) == COUNT and now() > self.next:
            for peer in self.room.peers:
                self.room.post(peer, f"have {self.role}")
            self.next = now() + 1

    def wait_for(self, ids):
        while not all(self.providers.get(k) in self.room.peers for k in ids):
            list(self.poll())

    def fetch(self, ids, hedge=False):
        token = secrets.token_hex(5)
        assigned = {i: self.providers[ids[i % len(ids)]] for i in range(COUNT)}
        result = {}
        start = now()
        retry = start
        first = None
        while len(result) < COUNT:
            if now() - start > 8:
                report("incomplete", len(result), len(self.room.peers))
                raise TimeoutError()
            if now() >= retry:
                for peer in set(assigned.values()):
                    indices = [str(i) for i in assigned if assigned[i] == peer and i not in result]
                    if indices:
                        self.room.post(peer, "get " + token + " " + " ".join(indices))
                retry = now() + 2.8
            if hedge and now() - start > 1.6:
                hedge = False
                for dest, alt in [(1, 2), (2, 1)]:
                    missing = [str(i) for i in assigned if i not in result and assigned[i] == self.providers[dest]]
                    if missing:
                        self.room.post(self.providers[alt], "get " + token + " " + " ".join(missing))
            for peer, msg in self.poll():
                if len(msg) != 4 or msg[1] != token:
                    continue
                i = int(msg[2])
                if i not in assigned or peer not in assigned.values() or i in result:
                    continue
                result[i] = self.verify(i, base64.b64decode(msg[3], validate=True))
                first = first or now()
        end = now()
        return result, round((first-start)*1000), round((end-start)*1000)

    def run(self):
        if self.role == 2:
            self.wait_for([1])
            for attempt in range(3):
                try:
                    self.have, first, end = self.fetch([1])
                    break
                except TimeoutError:
                    if attempt == 2:
                        raise
            report("mirrored", len(self.have), first, end)
        if self.role != 3:
            while not self.stop:
                list(self.poll())
            report("sent", self.role, self.sent)
            return

        self.wait_for([1, 2])
        if self.providers[1] == self.providers[2]:
            raise ValueError()
        report("two-sources")
        from web import make_view, Gtk
        from gi.repository import GLib
        window = Gtk.Window()
        view = make_view(True)
        window.add(view)
        window.show_all()
        loop = GLib.MainContext.default()

        def render(pieces):
            content = "".join("<style>" + pieces[i].decode("ascii") + "</style>" for i in range(COUNT))
            content += "".join(f'<p class="tile{i}">MeshTor experiment {i+1}</p>' for i in range(COUNT))
            marker = secrets.token_hex(8)
            view.load_html(f"<title>{marker}</title>" + content, "about:blank")
            deadline = now() + 5
            while now() < deadline:
                loop.iteration(False)
                if view.get_title() == marker and not view.is_loading():
                    return
                time.sleep(.002)
            raise TimeoutError()
        render({i:b"" for i in range(COUNT)})
        for label, ids in (("origin", [1]), ("split", [1, 2]), ("mirror", [2]), ("retry", [1, 2]),
                           ("mirror", [2]), ("origin", [1]), ("retry", [2, 1]), ("split", [2, 1]),
                           ("split", [1, 2]), ("retry", [1, 2]), ("mirror", [2]), ("origin", [1])):
            self.wait_for(ids)
            start = now()
            try:
                data, first, end = self.fetch(ids, label == "retry")
            except TimeoutError:
                report("miss", label)
                continue
            render(data)
            report(label, first, end, round((now()-start)*1000), sum(map(len, data.values())))
            time.sleep(.2)
        for peer in self.room.peers:
            self.room.post(peer, "done")
        time.sleep(1)
        window.destroy()


if __name__ == "__main__":
    if sys.argv[1:] == ["--make-fixture"]:
        fixture(Path("root/usr/local/lib/meshtor/swarm-lab"))
        raise SystemExit()
    if ("--disposable" not in sys.argv or "meshtor.private" not in Path("/proc/cmdline").read_text()
            or Path("/etc/meshtor-installed").exists() or os.geteuid() == 0 or not ROOT.is_dir()):
        raise SystemExit("Private test guests only")
    sys.path.insert(0, str(LIB))
    role = {"MeshLab1": 1, "MeshLab2": 2, "MeshLab3": 3}[Path("/sys/class/dmi/id/product_name").read_text().strip()]
    try:
        trial = Trial(role)
        report("started", role)
        try:
            trial.run()
        finally:
            if role == 3:
                for peer in trial.room.peers:
                    trial.room.post(peer, "done")
                time.sleep(.6)
            trial.room.close()
    except Exception as exc:
        import traceback
        report("failed", role, type(exc).__name__, traceback.extract_tb(exc.__traceback__)[-1].lineno)
        raise
