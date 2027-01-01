"""On a disposable live VM only. Print aggregate timings and counts, never URLs or page data."""
import json
from pathlib import Path
import sys
import time

if not __debug__ or "--disposable" not in sys.argv or Path("/etc/meshtor-installed").exists():
    raise SystemExit("Use a disposable live VM.")

from web_launch import Launch, TEXT_READY, traffic, ms
from web_vm import LIB, wait, settle, report, GLib
from destinations import onion_host


def js(view, code, timeout=3):
    result = []

    def done(widget, task, *_):
        try:
            result.append(widget.evaluate_javascript_finish(task).to_string())
        except GLib.Error:
            result.append("error")

    view.evaluate_javascript(code, -1, "Journey", None, None, done, None)
    wait(lambda: result, timeout)
    return result[0] if result else "timeout"


class Journey(Launch):
    def resource_started(self, view, item, request):
        self.requests += 1
        super().resource_started(view, item, request)

    def step(self, name, act, url, marker, test=False):
        self.commit = self.readable = self.visible_bytes = self.fault = None
        self.outstanding = set()
        self.probe, self.read_text = TEXT_READY, True
        self.lease_ms, self.requests = -1, 0
        before = sum(traffic())
        self.action_start = start = time.monotonic()
        act()
        if test and name.endswith("-first"):
            if "--baseline" not in sys.argv:
                pending = self.pending
                if "--skip-images" in sys.argv:
                    assert wait(lambda: self.wait_box.get_visible() or self.commit, 3)
                    assert self.wait_box.get_visible() and self.wait_images.get_visible()
                    self.wait_images.clicked()
                    assert not self.images and (not self.pending or self.pending is pending)
                if not wait(lambda: not self.pending, 48):
                    return False
                if self.site and self.site.is_loading() and not self.commit:
                    owner, view = self.owner, self.site
                    self.open(url)
                    assert self.owner is owner and self.site is view and not self.pending
                    report("repeat-during-get", 1)
            if not wait(lambda: self.readable or self.fault or self.notice.get_visible(), 48) or not self.readable:
                return False
            script = """(() => {const d = document.querySelector('#draft'); d.focus(); d.value = 'demo';
                document.querySelector('#check').click(); return document.querySelector('#check').textContent;})()"""
            assert js(self.site, script) == "clicked"
            report("button-ms", ms(start), "loading", int(self.site.is_loading()))
        done = wait(lambda: self.site and not self.pending and not self.site.is_loading()
                    and (self.commit or self.fault or self.notice.get_visible()), 50)
        elapsed = ms(start)
        amount = sum(traffic()) - before
        if done and self.commit and not self.readable:
            wait(lambda: self.readable, 1)
        ok = bool(done and self.commit and self.readable and not self.fault and
                  self.site.get_uri().rstrip('/') == url.rstrip('/') and
                  marker.lower() in (self.site.get_title() or "").lower())
        restored = -1
        if test and ok:
            restored = int(js(self.site, "document.body.dataset.restored") == "1")
        report(name, int(ok), round((self.readable-start)*1000) if self.readable else -1,
               elapsed, amount, self.requests, restored)
        if test and ok:
            assert not self.wait_box.get_visible()
            if "--baseline" not in sys.argv and name in ("fixture-back", "fixture-forward"):
                assert restored == 1
            if name.startswith("fresh"):
                assert not self.site.get_settings().get_enable_page_cache() and restored == 0
        settle(.15)
        return ok

    def trip(self, label, url, path, marker, test=False):
        next_url = url.rstrip('/') + path
        opt_in = test and "--baseline" not in sys.argv
        if opt_in:
            # The scripted fixture must opt in for its exact origin. The
            # public-site comparison retains the browser's strict defaults.
            self.probe, self.read_text = TEXT_READY, False
            self.requests, self.lease_ms, self.outstanding = 0, 0, set()
            self.open(url)
            # Only a normal initial submission can reuse a pending route.
            # Changing permissions explicitly requests a new one.
            pending = self.pending
            self.open(url)
            assert pending is not None and self.pending is pending
            if not wait(lambda: self.site and not self.pending and self.site.get_uri()
                        and not self.site.is_loading(), 50):
                return False
            assert not self.scripts and not self.third_party

        def first():
            if opt_in:
                self.toggle.set_active(True)
            else:
                self.open(url)

        if not self.step(label+'-first', first, url, marker, test):
            return False

        if test and "--skip-images" in sys.argv:
            view, owner = self.site, self.owner
            assert not view.get_settings().get_auto_load_images()
            assert js(view, "document.images[0].naturalWidth") == "0"
            self.pictures.set_active(True)
            assert wait(lambda: js(view, "document.images[0].naturalWidth") == "50", 15)
            assert view is self.site and owner is self.owner
            assert js(view, "document.querySelector('#draft').value") == "demo"
            report("image-toggle-kept-draft", 1)

        def follow():
            if test:
                js(self.site, "document.querySelector('#next').click()")
            else:
                self.open(next_url)

        if not self.step(label+'-link', follow, next_url, marker, test):
            return False
        for _ in range(2):
            if not self.step(label+'-back', self.previous, url, marker, test):
                return False
            if test:
                retained = js(self.site, "document.querySelector('#draft').value") == "demo"
                report('input-retained', int(retained))
                assert retained
            if not self.step(label+'-forward', self.next_page, next_url, marker, test):
                return False
        if test:
            self.history.archive(self.site)
            report("history-after-restore", int(list(self.history.past)[-2:] == [url, next_url]))
            if "--baseline" not in sys.argv:
                assert list(self.history.past)[-2:] == [url, next_url]
            js(self.site, "document.querySelector('#more').click()")
            assert wait(lambda: js(self.site, "document.querySelector('#more').textContent") == "loaded", 15)
            report("dynamic-content", 1)

            def submit():
                js(self.site, """document.querySelector('[name=value]').value = 'sample';
                    document.querySelector('#save').click()""")

            if not self.step("form", submit, url + "saved", marker, True):
                return False
            assert js(self.site, "document.querySelector('#saved').textContent") == "Saved"
            assert not self.site.get_settings().get_enable_page_cache()
            self.drop_site()
            settle()
            fresh = url + "fresh"
            for name, action, target in (("fresh", lambda: self.open(fresh), fresh),
                                         ("fresh-away", lambda: self.open(next_url), next_url),
                                         ("fresh-back", self.previous, fresh)):
                if not self.step(name, action, target, marker, True):
                    return False
        return True


def main():
    if "--skip-images" in sys.argv and ("--public" in sys.argv or "--baseline" in sys.argv):
        raise SystemExit("Use --skip-images only on the development fixture.")
    b = Journey(None, quick=True)
    if not wait(lambda: b.enabled, 110):
        raise SystemExit("Web unavailable")
    if "--public" in sys.argv:
        sites = json.loads((LIB / 'browser/sites.json').read_text())
        mirror = next(i['url'] for i in sites if i['name'] == 'Tor Project')
        cases = [("debian", "https://www.debian.org/", "/intro/about", "Debian"),
                 ("tor", "https://www.torproject.org/", "/about/history/", "Tor Project"),
                 ("onion", mirror, "/about/history/", "Tor Project")]
    else:
        host = Path('/tmp/journey-host').read_text().strip()
        assert onion_host(host)
        cases = [('fixture', 'http://'+host+'/', '/two', 'MeshTor journey', True)]
    failures = 0
    for case in cases:
        failures += int(not b.trip(*case))
        b.drop_site()
        settle(.3)
    report("journeys-failed", failures)
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
