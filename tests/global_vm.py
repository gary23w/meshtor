"""Live Tor scaling probe for disposable guests with isolated discovery."""
from pathlib import Path
import re
import subprocess
import sys
import time

LIB = Path("/usr/local/lib/meshtor")
sys.path.insert(0, str(LIB))
HERE = Path(__file__).resolve().parent


def report(*values):
    print("BTEST 0", *values, flush=True)


def main():
    assert "--disposable" in sys.argv and not Path("/etc/meshtor-installed").exists()
    assert "meshtor.discoverytest" in Path("/proc/cmdline").read_text().split()
    assert "MT_LAB=scale-" in Path("/etc/systemd/system/meshtor.service.d/qa.conf").read_text()
    match = re.fullmatch("MTScale([1-5])", Path("/sys/class/dmi/id/product_name").read_text().strip())
    assert match
    index = int(match[1])
    from workbench import Indicator
    meter = Indicator()
    last = None
    stage = index - 1
    start = time.monotonic()
    target = 4 if "--four-neighbors" in sys.argv else 3
    assert 1 <= index <= target + 1
    while stage <= target:
        status = meter.read()
        peers = status.get("peers", -1)
        if last != (peers, status.get("web")):
            last = peers, status.get("web")
            report("links", peers, int(bool(last[1])), int(time.monotonic() - start))
        if not status.get("web") or peers < stage:
            if time.monotonic() - start > 2500:
                return 1
            time.sleep(.6)
            continue
        if index <= 2 and "--deliver-only" not in sys.argv:
            report("stage", stage, peers)
            args = [sys.executable, "-I", "-B", str(HERE / "web_launch.py"),
                    "--disposable", "--quick", "--meter", "--global-scale"]
            if index == 2:
                args.append("--reverse")
            with subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as p:
                for line in p.stdout:
                    if line.startswith("BTEST "):
                        print(line.strip(), flush=True)
                        if " page-" in line:
                            report("peer-count", meter.read().get("peers", -1))
                report("web-end", stage, p.wait(), meter.read().get("peers", -1))
        stage += 1
    if "--deliver" in sys.argv or "--deliver-only" in sys.argv:
        sys.path.insert(0, str(HERE))
        return exercise(index)
    return 0


def traffic():
    rows = [list(map(int, s.split(":")[1].split())) for s in Path("/proc/net/dev").read_text().splitlines()[2:]
            if s.split(":")[0].strip() != "lo"]
    return sum(r[0] for r in rows), sum(r[8] for r in rows)


def fixture():
    import base64
    import hashlib
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    noise = hashlib.shake_256(b"Global pages test image").digest(256 * 768)
    pixels = b"".join(b"\0" + noise[i:i+768] for i in range(0, len(noise), 768))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 256, 256, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))
    article = "Global field guide\n<script>blocked</script>\n" + base64.b64encode(
        hashlib.shake_256(b"Public bulletin test text").digest(196608)).decode()
    return article[:256 * 1024], base64.b64encode(png).decode()


def exercise(index):
    # Optional test-only virtual serial input accepts single fixed digits.
    # No arbitrary commands, credentials, visitor accounts or URL inputs.
    import http.client
    import json
    import os
    import tty
    from web_vm import Browser, wait
    from workbench import Indicator

    meter = Indicator()
    assert meter.gate()
    view = Browser(None)
    assert wait(lambda: view.enabled and view.portal and not view.portal.is_loading(), 20)
    text, image = fixture()

    def api(action, **fields):
        conn = http.client.HTTPConnection("127.0.0.1", 9173, timeout=4)
        try:
            conn.request("POST", "/api", json.dumps(dict(action=action, **fields)),
                         {"Content-Type": "application/json", "Origin": "http://127.0.0.1:9173",
                          "X-MeshTor": meter.token})
            reply = conn.getresponse()
            assert reply.status == 200
            return json.loads(reply.read(2400000))
        finally:
            conn.close()

    def js(code):
        result = []

        def done(page, task, *_):
            try:
                result.append(page.evaluate_javascript_finish(task).to_int32())
            except Exception:
                result.append(-1)

        view.portal.evaluate_javascript("(() => {" + code + "})()", -1, "ScaleProbe", None, None, done, None)
        assert wait(lambda: result, 3) and result[0] >= 0
        return result[0]

    def click(selector):
        return js("const el=document.querySelector(" + json.dumps(selector) + ");"
                  "if (!el?.offsetWidth || el.disabled) return 0;el.scrollIntoView();el.click();return 1")

    def state():
        return api("state")["board"]

    def command(cmd):
        if cmd == 4 and index == 2:
            assert click("#publishGlobal")
            assert js("""
              const form = document.getElementById("editor");
              form.querySelector("[name=title]").value = "Field guide";
              form.querySelector("[name=body]").value = %s;
              const files = new DataTransfer();
              files.items.add(new File([Uint8Array.from(atob(%s), c=>c.charCodeAt(0))], "guide.png"));
              form.querySelector("[type=file]").files = files.files;
              form.querySelector("[name=public]").checked = true;
              document.getElementById("apply").click();return 1;
            """ % (json.dumps(text), json.dumps(image)))
            assert wait(lambda: state()["current"], 15)
            report("published", state()["current"]["total"])
        elif cmd == 6:
            if state()["current"]:
                assert wait(lambda: click("#clearGlobal"), 6)
                assert wait(lambda: not state()["current"], 5)
                assert wait(lambda: js("return Number(!document.getElementById('publicText').textContent)"), 6)
            report("cleared", index)
        elif cmd == 7:
            item = state()
            c = item["current"] or {}
            report("snapshot", meter.read()["peers"], len(item["items"]), int(c.get("sharing", False)),
                   c.get("sources", 0), c.get("received", 0), c.get("uploaded", 0),
                   item["items"][0]["sources"] if item["items"] else 0, int(item["reduced"]))
        elif cmd in (1, 2, 3, 5):
            expected = 1 if cmd == 5 else cmd
            assert wait(lambda: any(o["sources"] >= expected for o in state()["items"]), 62)
            assert wait(lambda: js("return Number(!!document.querySelector('#publicList button')?.offsetWidth)"), 9)
            item = state()["items"][0]
            assert not state()["current"]
            before = traffic()
            start = time.monotonic()
            assert click("#publicList button")
            assert wait(lambda: js("""
                const e=document.getElementById("publicText");
                if (!e?.offsetWidth || !e.textContent.startsWith("Global field guide")) return 0;
                e.scrollIntoView({block:"center"});
                return Number(e.getBoundingClientRect().top < innerHeight && !e.querySelector("script,iframe,a"));
            """), 65)
            visible = round((time.monotonic() - start) * 1000)
            first = traffic()
            assert wait(lambda: js("""
                const v = document.querySelector("#publicImage img");
                return Number(v?.naturalWidth === 256 && document.getElementById("publicText").textContent.length === 262144);
            """), 100)
            end = traffic()
            elapsed = round((time.monotonic() - start) * 1000)
            status = api("state")
            board = status["board"]
            c = board["current"]
            assert c["id"] == item["id"] and c["complete"] and not c["sharing"]
            identity = dict(id=c["id"], generation=status["generation"])
            assert api("global-read", **identity)["text"] == text
            assert api("global-image", **identity)["image"] == image
            report("delivery", cmd, item["sources"], c["contributors"], visible, elapsed, c["received"],
                   *(a - b for a, b in zip(first + end, before + before)), int(board["reduced"]))
            if cmd == 5:
                assert click("#publicActions button")
                assert wait(lambda: state()["current"]["sharing"], 5)
                report("relay", index)
        elif cmd == 8 and state()["current"]["sharing"]:
            assert click("#publicActions button")
            assert wait(lambda: not state()["current"]["sharing"], 5)
            report("unshared", index)

    fd = os.open("/dev/ttyS2", os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
    tty.setraw(fd)
    report("ready", index)

    def incoming():
        try:
            return os.read(fd, 1)
        except BlockingIOError:
            return b""

    while True:
        inp = []
        def receive():
            value = incoming()
            if value in tuple(bytes([i]) for i in range(49, 58)):
                inp.append(int(value))
            return bool(inp)
        if not wait(receive, 1400):
            return 1
        if inp[0] == 9:
            return 0
        try:
            command(inp[0])
        except Exception as err:
            tb = err.__traceback__
            while tb.tb_next:
                tb = tb.tb_next
            report("failed", inp[0], tb.tb_lineno)


if __name__ == "__main__":
    raise SystemExit(main())
