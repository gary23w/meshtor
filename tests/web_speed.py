"""Guest-only test. Use two disposable desktops. No browsing data leaves the VM."""
import json
from pathlib import Path
import sys
import time

if "--disposable" not in sys.argv or Path("/etc/meshtor-installed").exists():
    raise SystemExit("Use --disposable only on a fresh live test desktop.")

sys.path.insert(0, "/usr/local/lib/meshtor")
from web_vm import Browser, GLib, WK, LIB, memory, report, resource, wait, settle, verified

clock = time.monotonic
delays = []


class Timed(Browser):
    commit = 0

    def attach(self, *args):
        if not args[0] and "--full" in sys.argv:
            self.images = True
        view = super().attach(*args)
        if not args[0]:
            view.connect("resource-load-started", self.started)
        return view

    def started(self, view, item, request):
        generation = self.owner
        def finished(res):
            if self.owner is generation and res.get_response():
                self.resources += 1
                if (res.get_response().get_mime_type() or "").startswith("image/"):
                    self.image_count += 1
        item.connect("finished", finished)

    def changed(self, view, event):
        if self.site == view and event == WK.LoadEvent.COMMITTED:
            self.commit = clock()
        super().changed(view, event)


def tick():
    t = clock()
    delays.append(round(max(0, (t - tick.last)*1000 - 25)))
    tick.last = t
    return True


def visit(b, label, url, marker, repeat=False):
    start = clock()
    b.commit = b.resources = b.image_count = 0
    if repeat:
        b.reload()
    else:
        b.open(url)
    def finished():
        return (not b.pending and b.site is not None and not b.site.is_loading()
                and (b.commit >= start or b.notice.get_visible()))
    done = wait(finished, 60)
    elapsed = clock() - start
    ok = bool(done and b.commit >= start and b.site.get_uri())
    if ok:
        ok = verified(b.site, "tor") if marker is None else marker in resource(b.site)
    if not ok and b.site:
        b.site.stop_loading()
    report(label, int(ok), round(elapsed*1000), round((b.commit-start)*1000) if b.commit else -1,
           b.resources, b.image_count)
    settle(.2)
    return ok


def main():
    tick.last = clock()
    GLib.timeout_add(25, tick)
    start = clock()
    b = Timed(None)
    ready = wait(lambda: b.enabled, 155)
    report("portal", int(ready), round((clock()-start)*1000), *memory())
    if not ready:
        return 1
    if "--text" in sys.argv:
        b.reader.set_active(True)
    sites = json.loads((LIB / "browser/sites.json").read_text())
    onion = next(i["url"] for i in sites if i["name"] == "Tor Project")
    delays.clear()
    failed = 0
    for label, url, marker in [
            ("debian", "https://www.debian.org/", b"Debian"),
            ("tor-check", "https://check.torproject.org/api/ip", None),
            ("project", "https://www.torproject.org/", b"Tor Project"),
            ("onion", onion, b"Tor Project")]:
        success = visit(b, label, url, marker)
        if not success:
            b.home()
            settle(.4)
            success = visit(b, label + "-retry", url, marker)
        if success and "--text" in sys.argv:
            failed += int(bool(b.images or b.image_count or b.scripts or b.resources != 1))
        if success and label in ("debian", "onion"):
            if not visit(b, label+"-repeat", url, marker, repeat=True):
                failed += 1
        if success and label == "debian" and hasattr(b, "show_images") and not set(sys.argv).intersection(("--full", "--text")):
            b.show_find()
            b.find.set_text("Debian")
            found = wait(lambda: b.matches.get_text().isdigit(), 3)
            b.hide_find()
            cached = b.commit
            b.show_images()
            revealed = wait(lambda: b.image_count > 0, 12)
            ok = found and revealed and b.commit == cached and not b.find.get_text()
            report("find-and-reveal", int(found), int(revealed), int(cached == b.commit))
            failed += int(not ok)
        if label == "tor-check" and hasattr(b, "images") and not set(sys.argv).intersection(("--full", "--text")):
            report("images-reset", int(not b.images))
            failed += int(b.images)
        if not success:
            failed += 1
        if label == "project":
            report("site-memory", *memory())
    report("timer", sorted(delays)[int(len(delays)*.95)], max(delays))
    b.home()
    settle(.9)
    report("home", *memory())
    report("finished", failed)
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
