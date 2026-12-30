"""Exercise the production reading-copy paths. Run only via peer_web_vm on test media."""
from hashlib import sha256
from pathlib import Path
from time import monotonic as now, sleep

from peer_web_vm import api, report, role

# Same byte count as the old CSS fixture. No website or user material.
SIZE = 131064
TEXT = ("A public reading copy for the MeshTor transport test. " +
        "\n".join(sha256(str(i).encode()).hexdigest() for i in range(2050)))[:SIZE]


def usage():
    # Test guest totals include Tor housekeeping, WebKit and the desktop.
    cpu = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    links = [list(map(int, line.split(":")[1].split())) for line in
             Path("/proc/net/dev").read_text().splitlines()[2:] if line.split(":")[0].strip() != "lo"]
    return (sum(cpu), sum(cpu) - cpu[3] - cpu[4], sum(a[0] for a in links), sum(a[8] for a in links))


def exercise(count, index):
    state = api("state")
    generation = state["generation"]
    assert count and state["active"] != "global" and state["mode"] == "private"
    assert state["owner"] == (index == 1)
    if index == 1:
        api("publish", generation=generation, title="Public transport fixture",
            body=TEXT, source="https://www.debian.org/", public=True)
        report("published", len(TEXT))
        return 0
    reader = index == count + 1
    deadline = now() + 90
    while now() < deadline:
        item = api("state")["edition"]
        if item and (not reader or item["sources"] >= count):
            break
        sleep(.15)
    else:
        report("missing-sources", count, item["sources"] if item else 0)
        return 1
    key = item["id"]

    def act(action, **kw):
        return api(action, generation=generation, id=key, **kw)

    if not reader:
        act("sync")
        deadline = now() + 50
        while now() < deadline:
            if api("state")["edition"]["complete"]:
                assert act("read-copy")["text"] == TEXT
                act("share", enabled=True)
                report("replica", index)
                return 0
            sleep(.15)
        report("no-replica", index)
        return 1

    from web_vm import Browser, wait, settle, resource
    b = Browser(None)
    assert wait(lambda: b.enabled and b.portal and not b.portal.is_loading(), 15)

    def js(script):
        result = []

        def done(view, task, *_):
            result.append(view.evaluate_javascript_finish(task).to_int32())

        b.portal.evaluate_javascript("(() => {" + script + "})()", -1, "ReadingTest", None, None, done, None)
        assert wait(lambda: result, 3)
        return result[0]

    def click(label):
        return js("""
         const el = [...document.querySelectorAll('#copyActions button')].find(b => b.textContent === '%s');
         if (!el || !el.offsetWidth) return 0;
         el.scrollIntoView({block:'center'}); el.click(); return 1;
        """ % label)

    def visible():
        return js("""
          const a = document.getElementById('copyText');
          if (!a || !a.offsetWidth || a.textContent.length < 40) return 0;
          a.scrollIntoView({block:'center'});
          const range = document.createRange();
          range.selectNodeContents(a.firstChild);
          const rect = range.getClientRects()[0];
          if (!rect || !rect.width || rect.bottom <= 0 || rect.top >= innerHeight) return 0;
          return a.textContent.length;
        """)

    for trial in range(3):
        assert wait(lambda: js("""return Number([...document.querySelectorAll('#copyActions button')]
                          .some(b => b.textContent === 'Read from peers' && b.offsetWidth));"""), 10)
        before = usage()
        start = now()
        assert click("Read from peers")
        first = None
        while now() - start < 35:
            length = visible()
            if length and first is None:
                first = round(1000 * (now() - start))
            if length == SIZE:
                break
            settle(.02)
        else:
            report("incomplete", trial, length)
            return 1
        full = round(1000 * (now() - start))
        total, cpu, rx, tx = [end - begin for begin, end in zip(before, usage())]
        report("cost", trial, round(100*cpu/max(total, 1)), rx, tx)
        item = api("state")["edition"]
        assert item["complete"] and not item["sharing"] and act("read-copy")["text"] == TEXT
        report("reading", count, trial, item["sources"], item["contributors"], first, full)
        if role()[0] == "Slow":
            assert count == 2 and item["sources"] == 2 and item["contributors"] == 1
        # Reopen the portal and verify the same full text is available from RAM.
        begin = now()
        b.portal.reload()
        assert wait(lambda: b.portal.is_loading(), 2)
        assert wait(lambda: not b.portal.is_loading() and visible() == SIZE, 8)
        report("warm", trial, round(1000 * (now() - begin)))
        if trial == 2:
            assert click("Open live site ↗")
            assert js("document.getElementById('visit').click(); return 1")
            assert wait(lambda: b.pending or b.site, 3)
            assert b.excerpt.get_visible()
            assert wait(lambda: b.site and not b.site.is_loading(), 45)
            live = b.site.get_uri().startswith("https://www.debian.org/") and b"Debian" in resource(b.site)
            report("live", int(live), int(not b.excerpt.get_visible()))
            assert not b.excerpt.get_visible()
            b.home()
        assert click("Clear copy")
        assert wait(lambda: not visible(), 4)
        assert not api("state")["edition"]["received"]
        settle(.2)
    b.window.destroy()
    return 0
