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
from web_vm import GLib, Browser, LIB, WK, memory, report, wait, settle, verified, resource


def traffic():
    # Temporary guest-wide interface counters, including Tor overhead. No packet capture.
    rows = [list(map(int, line.split(":")[1].split())) for line in
            Path("/proc/net/dev").read_text().splitlines()[2:] if line.split(":")[0].strip() != "lo"]
    return sum(row[0] for row in rows), sum(row[8] for row in rows)


def ms(start):
    return round(1000 * (time.monotonic() - start))


# A local test-only proxy for readable text. Never log DOM content or URLs.
# Check a bounded number of laid-out text nodes in an isolated script world.
TEXT_READY = r"""(() => {
 if (!document.body) return false;
 const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
 const range = document.createRange();
 let length = 0;
 for (let i = 0; i < 500; ++i) {
    const t = walker.nextNode();
    if (!t) break;
    const s = t.textContent.trim();
    if (!s || !t.parentElement || t.parentElement.closest('script,style,template,noscript,[hidden]')) continue;
    range.selectNodeContents(t);
    const b = range.getBoundingClientRect();
    if (b.width < 1 || b.height < 1 || b.bottom <= 0 || b.top >= innerHeight || b.right <= 0 || b.left >= innerWidth) continue;
    const style = getComputedStyle(t.parentElement);
    if (style.visibility !== 'visible' || style.opacity === '0') continue;
    length += s.length;
    if (length >= 40) return true;
 }
 return false;
})()"""


class Launch(Browser):
    commit = readable = None

    def failed(self, view, event, uri, error):
        if self.site == view and not error.matches(WK.network_error_quark(), WK.NetworkError.CANCELLED):
            # Numeric codes only. Never record URIs, errors containing hostnames or page text.
            self.fault = (int(event), int(error.code))
        return super().failed(view, event, uri, error)

    def measure_text(self, view, commit):
        if self.site != view or commit != self.commit or self.readable:
            return False

        def checked(sender, result, *_):
            if self.site != sender or commit != self.commit or self.readable:
                return
            try:
                if sender.evaluate_javascript_finish(result).to_boolean():
                    self.readable = time.monotonic()
                    self.visible_bytes = traffic()
                elif time.monotonic() - commit < 35:
                    GLib.timeout_add(95, self.measure_text, sender, commit)
            except GLib.Error:
                pass

        view.evaluate_javascript(TEXT_READY, -1, "MeshTorBenchmark", None, None, checked, None)
        return False

    def changed(self, view, event):
        if self.site == view and event == WK.LoadEvent.COMMITTED:
            self.commit = time.monotonic()
            if self.read_text:
                GLib.idle_add(self.measure_text, view, self.commit)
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
    targets = [("debian", "https://www.debian.org/"),
               ("tor", "https://check.torproject.org/api/ip"), ("onion", onion)]
    if "--meter" in sys.argv:
        mirror = next(i["url"] for i in sites if i["name"] == "Debian")
        targets = [targets[0], targets[2], targets[1], ("torweb", "https://www.torproject.org/"), ("debonion", mirror)]
        if "--reverse" in sys.argv:
            targets.reverse()
    elif "--cross" in sys.argv:
        mirror = next(i["url"] for i in sites if i["name"] == "Debian")
        targets = [("torweb", "https://www.torproject.org/"), targets[1], ("debonion", mirror)]
        if "--reverse" in sys.argv:
            targets.reverse()
    for label, url in targets:
        b.commit = b.readable = b.fault = None
        b.read_text = label != "tor"
        b.entry.set_text(url)
        b.visible_bytes = None
        initial = traffic()
        start = time.monotonic()
        b.entry.emit("activate")
        loaded = wait(lambda: b.site and not b.pending and not b.site.is_loading() and
                      (b.commit or b.notice.get_visible()), 52)
        elapsed = ms(start)
        end_bytes = traffic()
        valid = bool(loaded and b.commit and b.site.get_uri())
        if valid and label in ("debian", "torweb", "debonion"):
            marker = b"Tor Project" if label == "torweb" else b"Debian"
            valid = b.site.get_uri().startswith(url) and marker in resource(b.site)
        elif valid:
            valid = verified(b.site, label)
        safeguards = bool(b.site and b.site.get_context().get_sandbox_enabled() and
                          b.site.get_context().is_ephemeral() and b.scripts == quick and b.images == quick)
        report("page-" + label, int(valid), int(safeguards), elapsed,
               round(1000 * (b.commit - start)) if b.commit else -1, *memory())
        if valid and b.read_text:
            wait(lambda: b.readable, .5)
            report("text-" + label, round((b.readable - start) * 1000) if b.readable else -1)
        if "--meter" in sys.argv:
            report("result-" + label, int(loaded), int(bool(b.commit)),
                   round((b.readable-start)*1000) if b.readable else -1,
                   *(b.fault or (-1, -1)), round(100*b.site.get_estimated_load_progress()) if b.site else -1)
            visible = b.visible_bytes or initial
            report("net-" + label, *(a - b for a, b in zip(visible + end_bytes, initial + initial)))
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
