"""Disposable live guests only. Check an official Debian package locally or via a second VM."""
import base64
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path("/usr/local/lib/meshtor")
sys.path.insert(0, str(ROOT))
import shared_apps as packages


def run():
    assert os.geteuid() == 0 and not Path("/etc/meshtor-installed").exists()
    assert "meshtor.private" in Path("/proc/cmdline").read_text().split()
    from peer_web_vm import role, api
    mode, count, idx = role()
    assert mode == "Package" and (count, idx) in ((0, 1), (1, 1), (1, 2))
    assert not Path("/usr/bin/hello").exists() and "--disposable" in sys.argv
    from workbench import Indicator
    probe = Indicator()
    deadline = time.monotonic() + 140
    while not (probe.gate() or {}).get("web"):
        assert time.monotonic() < deadline
        time.sleep(.5)
    print("BTEST 0 ready", flush=True)
    if count:
        while api("state")["peers"] != 1:
            assert time.monotonic() < deadline
            time.sleep(.5)
        state = api("state")
        assert state["active"] != "global" and state["owner"] == (idx == 1)
        gen = state["generation"]
        if idx == 2:
            deadline = time.monotonic() + 245
            while time.monotonic() < deadline:
                item = api("state")["collection"]
                if item and item["sources"]:
                    break
                time.sleep(.5)
            else:
                return 1
            scope = dict(generation=gen, id=item["id"])
            api("library-sync", **scope)
            deadline = time.monotonic() + 60
            while not api("state")["collection"]["complete"]:
                assert time.monotonic() < deadline
                time.sleep(.25)
            name, = api("library-catalog", **scope)["packages"]
            pkg = api("library-package", name=name, **scope)
            assert pkg["name"] == "hello"
            data = base64.b64decode(pkg["data"], validate=True)
            assert hashlib.sha256(data).hexdigest() == pkg["sha256"]
            print("BTEST 0 received", len(data), flush=True)
            return verify(data)
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"
    with tempfile.TemporaryDirectory(dir="/run") as d:
        for action in (["update", "--error-on=any"], ["download", "hello"]):
            p = subprocess.run(["apt-get", *packages.OPTIONS, *action], cwd=d, capture_output=True, timeout=200)
            print("BTEST 0", action[0], p.returncode, flush=True)
            if p.returncode:
                print("BTEST 0 index-error", *[int(k in p.stderr.lower()) for k in
                      (b"signature", b"certificate", b"timed out", b"connection", b"signed-by")], flush=True)
                return 1
        path, = Path(d).glob("hello_*.deb")
        data = path.read_bytes()
        if count:
            api("library-publish", generation=gen, title="Debian example", public=True,
                files=[dict(name=path.name, data=base64.b64encode(data).decode())])
            print("BTEST 0 published", len(data), flush=True)
            return 0
        return verify(data)


def verify(data):
    checksum = hashlib.sha256(data).hexdigest()
    with tempfile.NamedTemporaryFile(dir="/dev/shm", prefix="mt-package-") as stage:
        stage.write(data)
        stage.flush()
        p = subprocess.run(["/usr/bin/python3", "-I", "-B", str(ROOT / "shared_apps.py"),
                            "--install", "hello", stage.name, checksum], input=b"y\ny\n",
                           capture_output=True, timeout=170)
        print("BTEST 0 verify", int(b"Verified Debian candidate" in p.stdout), p.returncode, len(data), flush=True)
        assert p.returncode == 0
        assert subprocess.check_output(["/usr/bin/hello"]).strip().startswith(b"Hello")
    print("BTEST 0 installed 1", flush=True)
    return 0


if __name__ == "__main__":
    status = 1
    try:
        status = run()
    except Exception as exc:
        import traceback
        print("BTEST 0", type(exc).__name__, traceback.extract_tb(exc.__traceback__)[-1].lineno)
    print("BTEST 0 exit", status, flush=True)
    raise SystemExit(status)
