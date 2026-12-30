"""Compare a fresh address-bar launch and first visit on disposable live guests."""
import time
START = time.monotonic()
import inspect
import json
from pathlib import Path
import sys

if "--disposable" not in sys.argv or Path("/etc/meshtor-installed").exists():
    raise SystemExit("Use --disposable only on fresh test images.")

sys.path.insert(0, "/usr/local/lib/meshtor")
from web_vm import Browser, LIB, WK, memory, report, wait, settle, verified, resource


def ms(start):
    return round(1000 * (time.monotonic() - start))


class Launch(Browser):
    commit = None

    def changed(self, view, event):
        if self.site == view and event == WK.LoadEvent.COMMITTED:
            self.commit = time.monotonic()
        super().changed(view, event)


def main():
    quick = "--quick" in sys.argv and "quick" in inspect.signature(Launch).parameters
    b = Launch(None, quick=True) if quick else Launch(None)
    b.entry.grab_focus()
    if not wait(lambda: b.entry.is_focus() and b.window.get_mapped(), 10):
        report("focus-unavailable")
        return 1
    focus = ms(START)
    if not wait(lambda: b.enabled, 115):
        report("gateway-unavailable")
        return 1
    ready = ms(START)
    settle(.2)
    report("start", int(quick), focus, ready, *memory())
    sites = json.loads((LIB / "browser/sites.json").read_text())
    onion = next(i["url"] for i in sites if i["name"] == "Tor Project")
    failures = 0
    for label, url in (("debian", "https://www.debian.org/"),
                       ("tor", "https://check.torproject.org/api/ip"), ("onion", onion)):
        b.commit = None
        b.entry.set_text(url)
        start = time.monotonic()
        b.entry.emit("activate")
        loaded = wait(lambda: b.site and not b.pending and not b.site.is_loading() and
                      (b.commit or b.notice.get_visible()), 52)
        elapsed = ms(start)
        valid = bool(loaded and b.commit and b.site.get_uri() and
                     (b"Debian" in resource(b.site) if label == "debian" else verified(b.site, label)))
        safeguards = bool(b.site and b.site.get_context().get_sandbox_enabled() and
                          b.site.get_context().is_ephemeral() and b.scripts == quick and b.images == quick)
        report("page-" + label, int(valid), int(safeguards), elapsed,
               round(1000 * (b.commit - start)) if b.commit else -1, *memory())
        failures += int(not (valid and safeguards))
        if not valid and b.site:
            b.site.stop_loading()
    if quick:
        no_portal = b.portal is None
        b.home()
        home = wait(lambda: b.portal and b.enabled and not b.portal.is_loading() and b.portal.get_uri(), 12)
        report("handoff", int(no_portal), int(home and not b.owner and not b.site))
        failures += int(not no_portal or not home or b.owner is not None)
    report("finished", failures)
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
