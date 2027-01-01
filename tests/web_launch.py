"""Compare a fresh address-bar launch and first visit on disposable live guests."""
import time
START = time.monotonic()
import inspect
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

if "--disposable" not in sys.argv or Path("/etc/meshtor-installed").exists():
    raise SystemExit("Use --disposable only on fresh test images.")

sys.path.insert(0, "/usr/local/lib/meshtor")
from web_vm import GLib, Browser, LIB, WK, memory, report, wait, settle, verified, resource
from destinations import site_key


def traffic():
    # Temporary guest-wide interface counters, including Tor overhead. No packet capture.
    rows = [list(map(int, line.split(":")[1].split())) for line in
            Path("/proc/net/dev").read_text().splitlines()[2:] if line.split(":")[0].strip() != "lo"]
    return sum(row[0] for row in rows), sum(row[8] for row in rows)


def ms(start):
    return round(1000 * (time.monotonic() - start))


def response_proof(view, url, label):
    # Count an unfinished document separately only when the expected site
    # actually answered. Never return its address, text, headers or title.
    if not view:
        return 0, 0, 0
    main = view.get_main_resource()
    response = main.get_response() if main else None
    if not response:
        return 0, 0, 0
    status = response.get_status_code()
    expected = urlsplit(url)
    actual = urlsplit(response.get_uri() or "")
    same = (actual.netloc == expected.netloc and
            actual.scheme in {expected.scheme, "https"} and
            actual == urlsplit(view.get_uri() or ""))
    word = "tor project" if label in ("torweb", "onion") else "debian"
    title = label != "tor" and word in (view.get_title() or "").lower()
    return status, int(same), int(title)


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


# Count only visible search controls or real results. A script shell,
# a consent page or a challenge must never count as a completed search.
SEARCH_READY = """(() => {
 const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === "visible";
 return Array.from(document.querySelectorAll('a[href]')).some(a =>
   /debian[.]org/i.test(a.href) && a.innerText.trim() && visible(a));
})()"""
FORM_READY = """(() => Array.from(document.querySelectorAll('input[name=q],textarea[name=q]'))
 .some(el => el.getClientRects().length && !el.disabled && getComputedStyle(el).visibility === 'visible'))()"""


# Only used in separate disposable Form guests. Exercise the actual HTML
# form without submitting to a different service or exposing a user query.
SUBMIT = """(() => {
 const field = document.querySelector('input[name=q],textarea[name=q]');
 if (!field || !field.form || !field.getClientRects().length ||
     new URL(field.form.action).origin !== location.origin) return false;
 field.value = "debian";
 field.form.requestSubmit();
 return true;
})()"""


class Launch(Browser):
    commit = readable = None

    def load(self, target):
        # The gateway releases an onion navigation after stream setup.
        # For public HTTPS this can precede the remote connection.
        if self.lease_ms == -1:
            self.lease_ms = ms(self.action_start)
        super().load(target)

    def failed(self, view, event, uri, error):
        if self.site == view and not error.matches(WK.network_error_quark(), WK.NetworkError.CANCELLED):
            # Numeric codes only. Never record URIs, errors containing hostnames or page text.
            self.fault = (int(event), int(error.code))
        return super().failed(view, event, uri, error)

    def attach(self, local, proxy=None):
        view = super().attach(local, proxy)
        if not local:
            view.connect("resource-load-started", self.resource_started)
        return view

    def resource_started(self, view, item, request):
        # Aggregate only. No paths, addresses, response bodies or timing logs per resource.
        pending = self.outstanding
        pending.add(item)
        item.connect("finished", lambda resource: pending.discard(resource))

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

        view.evaluate_javascript(self.probe, -1, "MeshTorBenchmark", None, None, checked, None)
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
        duck = next(i["url"] for i in sites if i["name"] == "DuckDuckGo")
        api = targets[1]
        targets = [targets[0], targets[2], ("search", "debian"), api,
                   ("duck", duck), ("torweb", "https://www.torproject.org/"), ("debonion", mirror)]
        if "--compare-images" in sys.argv:
            targets = [("debonion", mirror), api, ("deblight", mirror)]
        if "--form" in sys.argv:
            targets = [api, ("duck", duck), ("form", None)]
        elif "--reverse" in sys.argv:
            targets.reverse()
    elif "--cross" in sys.argv:
        mirror = next(i["url"] for i in sites if i["name"] == "Debian")
        targets = [("torweb", "https://www.torproject.org/"), targets[1], ("debonion", mirror)]
        if "--reverse" in sys.argv:
            targets.reverse()
    if "--global-scale" in sys.argv:
        include = {"tor", "onion", "torweb"}
        if "--two-sites" in sys.argv:
            include.update(("debian", "debonion"))
        targets = [(k, u) for k, u in targets if k in include]
        targets = [(k, u) for k, u in targets if not any(x.startswith("--first-") for x in sys.argv)
                   or "--first-" + k in sys.argv]
        if not targets:
            return 1
    for label, url in targets:
        pictures = label != "deblight"
        if "--compare-images" in sys.argv:
            # Fresh site contexts in both directions. Never reload a previous
            # page as a side effect of toggling its image permission.
            b.drop_site()
            b.pictures.set_active(pictures)
        b.commit = b.readable = b.fault = None
        b.outstanding = set()
        b.probe = {"search": SEARCH_READY, "form": SEARCH_READY, "duck": FORM_READY}.get(label, TEXT_READY)
        b.read_text = label != "tor"
        if label == "form":
            if not b.site or not b.site.get_uri() or site_key(b.site.get_uri()) != site_key(duck):
                report("form-unavailable")
                return 1
        else:
            b.entry.set_text(url)
        b.visible_bytes = None
        initial = traffic()
        b.lease_ms = -1
        b.action_start = start = time.monotonic()
        if label == "form":
            b.site.evaluate_javascript(SUBMIT, -1, "MeshTorBenchmark", None, None, None, None)
        else:
            b.entry.emit("activate")
            if label == "search" and b.search_button.get_visible():
                b.search_button.clicked()
        limit = 100 if "--compare-images" in sys.argv else 52
        if "--repeat-onion" in sys.argv and label in ("onion", "duck", "debonion"):
            # Re-enter only the fixed library URL while still waiting. Never
            # repeat a form, search, redirect or an already released request.
            repeats = replaced = 0
            for _ in range(2):
                if wait(lambda: not b.pending, 1.25) or b.entry.get_text() != url:
                    break
                pending = b.pending
                b.entry.emit("activate")
                repeats += 1
                replaced += int(b.pending is not pending)
            report("repeat-" + label, repeats, replaced)
        loaded = wait(lambda: b.site and not b.pending and not b.site.is_loading() and
                      (b.commit or b.notice.get_visible()), max(0, limit - (time.monotonic() - start)))
        if loaded and label in ("search", "duck", "form") and b.commit and not b.fault:
            wait(lambda: b.readable, max(0, 52 - (time.monotonic() - start)))
        elapsed = ms(start)
        end_bytes = traffic()
        if "--two-sites" in sys.argv and "--global-scale" in sys.argv:
            report("proof-" + label, *response_proof(b.site, url, label))
        valid = bool(loaded and b.commit and b.site.get_uri())
        if valid and label in ("debian", "torweb", "debonion", "deblight"):
            marker = b"Tor Project" if label == "torweb" else b"Debian"
            valid = b.site.get_uri().startswith(url) and marker in resource(b.site)
        elif valid and label in ("search", "duck", "form"):
            valid = bool(b.readable and not b.fault and site_key(b.site.get_uri()) == site_key(duck))
        elif valid:
            valid = verified(b.site, label)
        safeguards = bool(b.site and b.site.get_context().get_sandbox_enabled() and
                          b.site.get_context().is_ephemeral() and not b.scripts and not b.third_party
                          and b.images == pictures
                          and b.site.get_settings().get_auto_load_images() == pictures)
        report("page-" + label, int(valid), int(safeguards), elapsed,
               round(1000 * (b.commit - start)) if b.commit else -1, *memory())
        if valid and b.read_text:
            wait(lambda: b.readable, .5)
            report("text-" + label, round((b.readable - start) * 1000) if b.readable else -1)
        if "--meter" in sys.argv:
            report("lease-" + label, b.lease_ms)
            responses = [item.get_response() for item in b.outstanding]
            report("open-" + label, len(responses), sum(r is None for r in responses),
                   sum(bool(r and (r.get_mime_type() or "").startswith("image/")) for r in responses))
            report("result-" + label, int(loaded), int(bool(b.commit)),
                   round((b.readable-start)*1000) if b.readable else -1,
                   *(b.fault or (-1, -1)), round(100*b.site.get_estimated_load_progress()) if b.site else -1)
            visible = b.visible_bytes or initial
            if "--two-sites" in sys.argv and b.visible_bytes:
                # Text detection can finish after WebKit's load event. Keep
                # the interval ending at the later of these two observations.
                end_bytes = tuple(max(early, last) for early, last in zip(visible, end_bytes))
            report("net-" + label, *(a - b for a, b in zip(visible + end_bytes, initial + initial)))
        failures += int(not (valid and safeguards))
        if not valid and b.site:
            b.site.stop_loading()
        b.outstanding.clear()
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
