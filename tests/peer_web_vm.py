"""Disposable private-boot fixture for measuring the same pages at known peer counts.

The test overlay calls configure() in the portal before starting its listener.
The fixture contains throwaway room credentials. Never distribute a test ISO.
"""
import http.client
import json
from pathlib import Path
import re
import sys
import time

LIB = Path("/usr/local/lib/meshtor")
sys.path.insert(0, str(LIB))


def role():
    boot = Path("/proc/cmdline").read_text().split()
    assert not Path("/etc/meshtor-installed").exists()
    label = Path("/sys/class/dmi/id/product_name").read_text().strip()
    match = re.fullmatch(r"(Speed|Books|Cross|Guard|Slow|Meter|Form|Images|Atlas|Delta|Rally|Package)([0-3])-([1-4])", label)
    assert match and ("meshtor.discoverytest" if match[1] == "Rally" else "meshtor.private") in boot
    return match[1], int(match[2]), int(match[3])


def configure(hub):
    import pages
    mode, count, index = role()
    if mode == "Rally" or count == 0 and mode in ("Speed", "Cross", "Guard", "Meter", "Form", "Images", "Package"):
        return
    seed = (LIB / f"test-{mode}-{count}").read_bytes()
    assert len(seed) == 48 and hub.mode == "private" and not hub.storage
    owner = pages.create("Test publisher", "mint", False, False, "")
    owner["owner"] = pages.encode(seed[:32])
    owner["secret"] = seed[32:].hex()
    owner["token"] = "mt1.t" + pages.encode(pages.signing(owner).public_key().public_bytes_raw() + seed[32:])
    key = pages.details(owner["token"])["id"]
    hub.records[key] = owner if index == 1 else pages.join(owner["token"], "", "", False)
    hub.records[key]["web"] = True
    hub.switch(key)
    if mode == "Slow" and index == 2:
        # Disposable fault injection. Advertise availability but leave requests unanswered.
        import editions
        editions.Edition.serve = lambda *args: None


def api(action, **params):
    from workbench import Indicator
    probe = Indicator()
    assert probe.gate()
    c = http.client.HTTPConnection("127.0.0.1", 9173, timeout=15 if action == 'library-publish' else 4)
    try:
        c.request("POST", {"publish": "/publish", "library-publish": "/collection"}.get(action, "/api"), json.dumps(dict(action=action, **params)),
                  {"Origin": "http://127.0.0.1:9173", "Content-Type": "application/json", "X-MeshTor": probe.token})
        r = c.getresponse()
        assert r.status == 200
        return json.loads(r.read(11500000))
    finally:
        c.close()


def report(*values):
    print("BTEST 0", *values, flush=True)


def main():
    assert "--disposable" in sys.argv
    mode, count, index = role()
    from workbench import Indicator
    probe = Indicator()
    start = time.monotonic()
    deadline = start + 190
    first = None
    while True:
        status = probe.read()
        if first is None and status.get("peers", 0) > 0:
            first = time.monotonic()
            report("first-link", round(1000 * (first - start)), round(1000 * first))
        if status.get("web") and status.get("peers", -1) == count:
            break
        if time.monotonic() > deadline:
            report("no-quorum", count, status.get("peers", -1))
            if mode == "Meter" and status.get("web"):
                break
            return 1
        time.sleep(.4)
    report("peers-start", count, index, round(1000 * (time.monotonic() - start)))
    if mode == "Rally":
        time.sleep(8)
        report("held", probe.read().get("peers", -1))
        return 0
    if mode == "Delta":
        from delta_vm import exercise
        return exercise(count, index)
    if mode == "Atlas":
        from atlas_vm import exercise
        return exercise(count, index)
    if mode == "Guard":
        from web_vm import main as checks
        sys.argv.append("--controls")
        return checks()
    if mode in ("Books", "Slow"):
        from books_vm import exercise
        return exercise(count, index)
    import subprocess
    extra = (["--cross"] + (["--reverse"] if index % 2 == 0 else [])) if mode == "Cross" else []
    if mode == "Form":
        extra = ["--meter", "--form"]
    if mode in ("Meter", "Images"):
        extra = ["--meter"] + (["--reverse"] if index % 2 == 0 else [])
        if mode == "Images":
            extra.append("--compare-images")
    p = subprocess.Popen([sys.executable, "-I", "-B", str(LIB / "web_launch.py"), "--disposable", "--quick", *extra],
                         text=True, stdout=subprocess.PIPE)
    for line in p.stdout:
        if line.startswith("BTEST "):
            print(line.strip(), flush=True)
            if " page-" in line:
                report("peer-count", probe.read().get("peers", -1))
    report("peers-end", probe.read().get("peers", -1))
    return p.wait()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        import traceback
        report("exception", type(exc).__name__, traceback.extract_tb(exc.__traceback__)[-1].lineno)
        raise
