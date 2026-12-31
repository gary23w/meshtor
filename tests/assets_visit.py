"""Desktop probes for the controlled website. Only numeric results leave a guest."""
from pathlib import Path
import base64
import json
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if "--disposable" not in sys.argv or "meshtor.discoverytest" not in Path("/proc/cmdline").read_text().split():
    raise SystemExit(1)
from assets_site import fixtures
from web_launch import Launch, TEXT_READY, traffic, ms
from web_vm import report, wait, resource

built = "--built-pack" in sys.argv
local_pack = built or "--source-images" in sys.argv
origin = "https://example.org" if local_pack else "http://" + (HERE / "hostname").read_text().strip()
page, images, _ = fixtures(origin)
speed = "--speed" in sys.argv
if speed:
    from speed_origin import bundle
    page, mixed, _ = bundle(origin)


def js(view, code):
    result = []

    def done(sender, task, *_):
        try:
            result.append(sender.evaluate_javascript_finish(task).to_int32())
        except Exception:
            result.append(-1)

    view.evaluate_javascript("(() => {" + code + "})()", -1, "ImageTest", None, None, done, None)
    assert wait(lambda: result, 4) and result[0] >= 0
    return result[0]


def main(op):
    b = Launch(None)
    assert wait(lambda: b.enabled and b.portal and b.portal.get_uri() and not b.portal.is_loading(), 35)
    b.readable = b.fault = b.commit = b.visible_bytes = None
    b.probe, b.read_text, b.outstanding = TEXT_READY, True, set()
    b.lease_ms = -1
    portal = b.portal

    def click(selector):
        return js(portal, "const el=document.querySelector(" + json.dumps(selector) + ");"
                  "if (!el?.offsetWidth || el.disabled) return 0;el.scrollIntoView();el.click();return 1")

    def shown(selector):
        return js(portal, "return Number(!!document.querySelector(" + json.dumps(selector) + ")?.offsetWidth)")

    if built and op == 4:
        pack = (HERE / "site.mtpack").read_text("ascii")
        obj = json.loads(pack)
        assert obj["origin"] == origin and wait(lambda: click("#publishAssets"), 9)
        assert js(portal, """
          const f = document.getElementById("editor");
          f.querySelector("[name=title]").value = "Public colors";
          f.querySelector("[name=origin]").value = %s;
          const list = new DataTransfer();
          list.items.add(new File([%s], "site.mtpack"));
          f.querySelector("[type=file]").files = list.files;
          f.querySelector("[name=public]").checked = true;
          document.getElementById("apply").click();return 1;
        """ % (json.dumps(origin),json.dumps(pack)))
        assert wait(lambda: shown("#assetVisit"), 10)
        assert js(portal, "return Number(document.getElementById('publicActions').textContent.includes("
                  + json.dumps(obj["token"]) + "))")
        report("publication", sum(len(base64.b64decode(i)) for i in obj["files"]))
        return
    if op == 4 or (speed and op == 0):
        files = mixed if op == 0 else images
        assert wait(lambda: click("#publishAssets"), 9)
        assert js(portal, """
          const f = document.getElementById("editor");
          f.querySelector("[name=title]").value = "Public images";
          f.querySelector("[name=origin]").value = %s;
          const list = new DataTransfer();
          for (const [n,s] of %s.entries()) {
              const ext = ["png","png","webp","jpg","avif","css"][n];
              list.items.add(new File([Uint8Array.from(atob(s), c=>c.charCodeAt(0))], "tile"+n+"."+ext));
          }
          f.querySelector("[type=file]").files = list.files;
          f.querySelector("[name=public]").checked = true;
          if (list.files.length > 2) f.querySelector("[name=updates]").checked = true;
          document.getElementById("apply").click();return 1;
        """ % (json.dumps(origin), json.dumps([base64.b64encode(i).decode() for i in files])))
        assert wait(lambda: shown("#assetVisit"), 10)
        report("publication", sum(map(len, files)))
        return
    if speed and op == 8:
        assert wait(lambda: shown("#subscriptions .unsubscribe") or shown("#publicList .subscribe"), 24)
        if shown("#subscriptions .unsubscribe"):
            assert click("#subscriptions .unsubscribe")
            assert wait(lambda: not shown("#subscriptions .unsubscribe"), 8)
        assert wait(lambda: click("#publicList .subscribe"), 23)
        before, start = traffic(), time.monotonic()
        assert js(portal, """
            document.querySelector('#fields [name=consent]').checked = true;
            document.getElementById('apply').click();return 1;
        """)
        assert wait(lambda: shown("#subscriptions .unsubscribe"), 8)
        report("subscribed", 1)
        assert wait(lambda: shown("#subscriptions .openPack"), 105)
        report("setup", ms(start), *(a-b for a,b in zip(traffic(), before)))
        contributors = js(portal, "return Number(document.querySelector('#subscriptions .openPack').dataset.contributors)")
        report("contributors", contributors)
        assert 1 <= contributors <= 3
        return
    if op == 5:
        assert wait(lambda: shown("#publicList button"), 24)
        before, start = traffic(), time.monotonic()
        assert click("#publicList button")
        if not wait(lambda: shown("#assetVisit"), 100):
            report("pack-timeout", ms(start), *(a-b for a,b in zip(traffic(), before)))
            report("verified-bytes", js(portal, "return document.getElementById('publicProgress').value"))
            report("paused", js(portal, "return Number(document.querySelector('#publicActions button')?.textContent==='Resume')"))
            raise AssertionError("No verified copy")
        report("pack", ms(start), *(a-b for a,b in zip(traffic(), before)))
        if speed or local_pack:
            count = js(portal, """return Number(document.getElementById(
                'publicStatus').textContent.match(/([0-9]+) contributor/)[1])""")
            assert 1 <= count <= 3
            report("contributors", count)
        return
    if op == 6:
        assert wait(lambda: click("#clearGlobal"), 8)
        assert wait(lambda: not shown("#assetVisit"), 7)
        report("clear", 1)
        return
    if op == 7:
        assert wait(lambda: shown("#assetVisit"), 9)
        assert click("#publicActions button")
        assert wait(lambda: js(portal, 'return Number(document.querySelector("#publicActions button")?.textContent==="Stop sharing")'), 6)
        report("relay", 1)
        return
    selector = "#subscriptions .openPack" if speed else "#assetVisit"
    if op in (0, 3, 10):
        assert wait(lambda: shown(selector), 70)
        if speed:
            report("revision", js(portal, "return Number(document.querySelector('#subscriptions .openPack').dataset.revision)"))
    initial = traffic()
    b.action_start = start = time.monotonic()
    if op == 2:
        b.entry.set_text(origin + "/")
        b.entry.emit("activate")
    else:
        assert click(selector)
    loaded = wait(lambda: b.site and b.commit and not b.pending and not b.site.is_loading(), 56)
    end, final = ms(start), traffic()
    valid = bool(loaded and b.site.get_uri() == origin + "/" and not b.fault and resource(b.site) == page)
    if valid:
        wait(lambda: bool(b.readable), .6)
    first = round((b.readable - start)*1000) if b.readable else -1
    guarded = bool(b.site and b.site.get_context().is_ephemeral() and b.site.get_context().get_sandbox_enabled()
                   and b.images and b.site.get_settings().get_auto_load_images())
    report("visit", int(valid), int(guarded), first, end, *(a-b for a,b in zip(final, initial)))
    assert valid and guarded
    # Validate both CSS sources and the actual colored swatches. No page
    # JavaScript, second requests, canvas readback or stored screenshots.
    from gi.repository import Gdk
    result = js(b.site, """
        let code = 0;
        for (const el of document.querySelectorAll("div")) {
            const source = getComputedStyle(el).backgroundImage;
            if (el.offsetWidth && source.startsWith("url(")) {
                if (source.includes("data:image/")) code += 10;
                else if (source.includes(".onion/tile")) code += 1;
            }
        }
        return code;
    """)
    report("render", result)
    if speed:
        style = js(b.site, """return Number(getComputedStyle(document.querySelector('h1')).color === 'rgb(17, 119, 51)')""")
        report("style", style)

    def swatches():
        window = b.window.get_window()
        pixels = Gdk.pixbuf_get_from_window(window, 0, 0, window.get_width(), window.get_height())
        if not pixels:
            return False
        data = pixels.get_pixels()
        if speed:
            colors = [(23, 145, 89), (192, 68, 101), (240, 180, 30), (40, 120, 210), (190, 75, 230)]
            counts = [0] * len(colors)
            for y in range(0, pixels.get_height(), 6):
                for x in range(0, pixels.get_width(), 6):
                    p = y*pixels.get_rowstride()+x*pixels.get_n_channels()
                    for i, rgb in enumerate(colors):
                        if abs(rgb[0]-data[p])<=9 and abs(rgb[1]-data[p+1])<=9 and abs(rgb[2]-data[p+2])<=9:
                            counts[i] += 1
            return sum(n > 25 for n in counts) == 5
        return all(data.count(bytes(rgb)) > 150 for rgb in [(23, 145, 89), (192, 68, 101)])

    painted = wait(swatches, 2)
    report("paint", int(bool(painted)))
    assert painted
    if speed:
        assert (result, style) == ((50, 1) if op == 3 else (5, 0))
    else:
        assert result == (20 if op == 3 else 2)


if __name__ == "__main__":
    try:
        main(int(sys.argv[2]))
    except Exception as exc:
        trace = exc.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        report("failed", trace.tb_lineno)
        raise SystemExit(1)
