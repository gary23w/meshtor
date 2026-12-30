"""Owner-initiated install of a collection package. No browser privilege bridge."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile

LIB = Path(__file__).resolve().parent
MAX = 8 * 1024 * 1024
NAME = r"[a-z0-9][a-z0-9+.-]{1,80}"
# Use only the distribution archive key and fixed repositories. Do not
# prune unrelated list files when refreshing this restricted view.
OPTIONS = ["-o", "Dir::Etc::sourcelist=/usr/local/share/meshtor/shared.list",
           "-o", "Dir::Etc::sourceparts=-", "-o", "Dir::Cache::pkgcache=",
           "-o", "Dir::Cache::srcpkgcache=", "-o", "APT::Get::List-Cleanup=false",
           "-o", "Acquire::AllowInsecureRepositories=false",
           "-o", "Acquire::AllowDowngradeToInsecureRepositories=false",
           "-o", "Acquire::Check-Valid-Until=true", "-o", "APT::Get::AllowUnauthenticated=false"]


def require(ok, message="Unable to verify this shared package."):
    if not ok:
        raise ValueError(message)


def checked_version(name, data, record):
    require(re.fullmatch(NAME, name) and 0 < len(data) <= MAX)
    fields = {}
    for line in record.strip().splitlines():
        k, sep, value = line.partition(": ")
        if sep and k in ("Package", "Version", "Architecture", "SHA256", "Size"):
            require(k not in fields)
            fields[k] = value
    require(fields.get("Package") == name and fields.get("Architecture") in ("amd64", "all")
            and re.fullmatch(r"[0-9A-Za-z.+:~_-]{1,128}", fields.get("Version", ""))
            and fields.get("Size") == str(len(data))
            and fields.get("SHA256") == hashlib.sha256(data).hexdigest(),
            "This file does not match the current Debian candidate. Nothing installed.")
    return fields["Version"]


def authorize(name, data):
    require(re.fullmatch(NAME, name) and len(data) <= MAX)
    subprocess.run(["/usr/bin/apt-get", *OPTIONS, "update", "--error-on=any"], check=True)
    catalog = subprocess.run(["/usr/bin/apt-cache", *OPTIONS, "--no-all-versions", "show", "--", name],
                             stdout=subprocess.PIPE, text=True, check=True)
    return checked_version(name, data, catalog.stdout)


def install(name, location, expected):
    require(os.geteuid() == 0 and re.fullmatch(NAME, name))
    require(re.fullmatch(r"/dev/shm/mt-package-[a-z0-9_]{8,32}", location))
    fd = os.open(location, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= MAX)
        data = f.read(MAX + 1)
    require(hashlib.sha256(data).hexdigest() == expected)
    version = authorize(name, data)
    # After checking the signed archive, use only the exact bytes in our
    # private snapshot. Never parse or execute a peer-supplied .deb first.
    with tempfile.TemporaryDirectory(dir="/run", prefix="mt-verified-") as d:
        verified = Path(d) / "verified.deb"
        verified.write_bytes(data)
        verified.chmod(0o644)
        Path(d).chmod(0o711)
        cmd = ["/usr/bin/apt-get", *OPTIONS, "--no-remove"]
        args = ["install", "--", str(verified)]
        subprocess.run(cmd + ["--simulate"] + args, check=True)
        print(f"\nVerified Debian candidate {name} {version}. Review the changes above.")
        if input("Install this software and required dependencies? [y/N] ").strip().lower() == "y":
            subprocess.run(cmd + args, check=True)


def request(token, op, **fields):
    conn = http.client.HTTPConnection("127.0.0.1", 9173, timeout=5)
    try:
        conn.request("POST", "/api", json.dumps(dict(action=op, **fields)),
                     {"Origin": "http://127.0.0.1:9173", "X-MeshTor": token, "Content-Type": "application/json"})
        resp = conn.getresponse()
        require(resp.status == 200, "Refresh the collection in Internets and try again.")
        return json.loads(resp.read(11500000))
    finally:
        conn.close()


def review():
    sys.path.insert(0, str(LIB))
    from workbench import Indicator
    probe = Indicator()
    require(probe.gate(), "Open Internets first.")
    state = request(probe.token, "state")
    book = state.get("collection")
    require(book and book["complete"], "In Internets, get verified files from a shared collection first.")
    require(state["web"], "Enable Tor web access to verify the Debian catalog.")
    scope = dict(id=book["id"], generation=state["generation"])
    files = request(probe.token, "library-catalog", **scope)["packages"]
    require(files, "This collection has no Debian packages.")
    for n, item in enumerate(files, 1):
        require(re.fullmatch(r"[a-zA-Z0-9._+%~-]{1,120}", item))
        print(n, item)
    n = int(input("Choose a package number or press Ctrl+C to cancel. "))
    require(1 <= n <= len(files))
    result = request(probe.token, "library-package", name=files[n-1], **scope)
    name = result["name"]
    data = base64.b64decode(result["data"], validate=True)
    checksum = hashlib.sha256(data).hexdigest()
    require(result["id"] == book["id"] and re.fullmatch(NAME, name) and len(data) <= MAX
            and result["sha256"] == checksum)
    print(f"\n{name} · {len(data)} bytes\nSHA-256 {checksum}")
    print("The owner signature identifies the publisher. Debian verification and owner approval are still required.")
    if input("Refresh the Debian catalog through Tor and check this file? [y/N] ").strip().lower() != "y":
        return
    with tempfile.NamedTemporaryFile(dir="/dev/shm", prefix="mt-package-") as stage:
        stage.write(data)
        stage.flush()
        command = ["/usr/bin/python3", "-I", "-B", str(LIB / "shared_apps.py"),
                   "--install", name, stage.name, checksum]
        if Path("/etc/meshtor-installed").exists():
            command = ["/usr/bin/sudo", "--", *command]
        else:
            require("meshtor.owner" in Path("/proc/cmdline").read_text().split())
            command = ["/usr/bin/su", "--login", "root", "--command", shlex.join(command)]
        subprocess.run(command, check=True)


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["--install"] and len(sys.argv) == 5:
            install(*sys.argv[2:])
        elif len(sys.argv) == 1:
            review()
        else:
            raise SystemExit(2)
    except (OSError, KeyError, TypeError, ValueError, EOFError, KeyboardInterrupt,
            subprocess.CalledProcessError, http.client.HTTPException) as exc:
        print(str(exc) if type(exc) is ValueError else "Package review stopped. Check Tor and owner access.")
        raise SystemExit(1)
