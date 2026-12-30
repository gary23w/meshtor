"""Disposable two-guest collection round trip. The synthetic archive never enters APT."""
import base64
import json
from hashlib import sha256
from time import monotonic, sleep

from books_vm import usage
from peer_web_vm import api, report

FILES = {
    "index.html": b'<h1>Atlas home</h1><script>document.title="wrong"</script>'
                  b'<a href="handbook.md">Field guide</a><img src="pixel.png">'
                  b'<img src="https://invalid.invalid/test"><iframe>ignored</iframe>',
    "handbook.md": b"# Compass\nEach guest must choose whether to share.",
    "pixel.png": base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFAAH/VscvDQAAAABJRU5ErkJggg=="),
    "color.css": b"body { color: blue }",
    "example.deb": b"!<arch>\ndebian-binary " + b"".join(sha256(str(i).encode()).digest() for i in range(12288)),
}


def exercise(count, index):
    state = api("state")
    gen = state["generation"]
    assert count and state["active"] != "global" and state["mode"] == "private"
    assert state["owner"] == (index == 1)
    if index == 1:
        js, wait = browser()
        files = {k: base64.b64encode(v).decode() for k, v in FILES.items()}
        assert wait(lambda: js("return Number(!!document.getElementById('publishBundle')?.offsetWidth)"), 10)
        assert js("""
            document.getElementById('publishBundle').click();
            const form = document.getElementById('editor');
            const data = new DataTransfer();
            for (const [name, value] of Object.entries(%s)) {
                const bytes = Uint8Array.from(atob(value), c => c.charCodeAt(0));
                data.items.add(new File([bytes],name));
            }
            form.querySelector('[type=file]').files = data.files;
            form.querySelector('[name=title]').value = 'Test collection';
            form.querySelector('[name=public]').checked = true;
            document.getElementById('apply').click();
            return 1;
        """ % json.dumps(files))
        assert wait(lambda: api("state")["collection"], 10)
        report("published", len(FILES))
        return 0
    end = monotonic() + 55
    while monotonic() < end:
        c = api("state")["collection"]
        if c and c["sources"]:
            break
        sleep(.2)
    else:
        report("missing-collection")
        return 1
    assert not c["complete"] and not c["sharing"] and c["received"] == 0
    if count > 1 and index == 2:
        api("library-sync", generation=gen, id=c["id"])
        end = monotonic() + 50
        while monotonic() < end:
            if api("state")["collection"]["complete"]:
                api("library-share", generation=gen, id=c["id"], enabled=True)
                report("replica", 1)
                return 0
            sleep(.15)
        return 1
    if count > 1:
        end = monotonic() + 55
        while monotonic() < end:
            if api("state")["collection"]["sources"] >= 2:
                break
            sleep(.2)
        else:
            return 1
    js, wait = browser()
    return read(js, wait, count, gen, c)


def browser():
    from web_vm import Browser, wait
    b = Browser(None)
    assert wait(lambda: b.enabled and b.portal and not b.portal.is_loading(), 15)

    def js(script):
        result = []

        def done(view, task, *_):
            result.append(view.evaluate_javascript_finish(task).to_int32())

        b.portal.evaluate_javascript("(() => {" + script + "})()", -1, "CollectionTest", None, None, done, None)
        assert wait(lambda: result, 3)
        return result[0]

    return js, wait


def read(js, wait, count, gen, c):
    assert wait(lambda: js("return Number(!!document.querySelector('#bundleButtons button')?.offsetWidth)"), 10)
    before = usage()
    start = monotonic()
    assert js("document.querySelector('#bundleButtons button').click();return 1")
    assert wait(lambda: js("""
        const v = document.getElementById('bundleView');
        if (!v.offsetWidth || !v.textContent.includes('Atlas home')) return 0;
        v.scrollIntoView({block:'center'});
        return Number(!v.querySelector('a,iframe,script,form') && v.querySelectorAll('img').length === 1 &&
                      v.querySelector('img').naturalWidth === 1 && !v.textContent.includes('wrong'));
    """), 50)
    after = usage()
    report("collection-view", round(1000 * (monotonic()-start)), after[2]-before[2], after[3]-before[3])
    assert js("""
        const v = document.getElementById('bundleView');
        v.querySelector('button').click();
        const s = document.getElementById('bundleFind');
        s.value = 'compass';s.dispatchEvent(new Event('input'));
        return Number(v.textContent.includes('Each guest') && document.querySelectorAll('#bundleFiles button').length === 1);
    """)
    received = api("state")["collection"]
    assert not received["sharing"] and received["contributors"] == min(count, 2)
    report("contributors", received["contributors"])
    archive = api("library-package", generation=gen, id=c["id"], name="example.deb")
    assert base64.b64decode(archive["data"]) == FILES["example.deb"]
    assert archive["sha256"] == sha256(FILES["example.deb"]).hexdigest()
    api("library-share", generation=gen, id=c["id"], enabled=True)
    assert api("state")["collection"]["sharing"]
    api("library-discard", generation=gen, id=c["id"])
    assert not api("state")["collection"]["complete"]
    assert wait(lambda: js("return Number(!document.getElementById('bundleView').childNodes.length)"), 10)
    report("verified-files", len(FILES))
    return 0
