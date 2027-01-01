"""Offline project creation, file verification and a local Debian software catalog."""
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from durable import flush_file, sync_folder

# Only the fixed package names below can enter a bundle transaction. APT still
# authenticates the index and resolves dependencies on the user's machine.
PACKS = {
    "steam": ("Steam for Linux", "Debian installer and Mesa Vulkan. Account sign-in and online games may be blocked.",
              ("steam-installer", "libglx-mesa0:i386", "libgl1-mesa-dri:i386",
               "mesa-vulkan-drivers", "mesa-vulkan-drivers:i386",
               "libproxychains4", "libproxychains4:i386")),
    "office": ("Documents", "LibreOffice Writer and Calc", ("libreoffice-writer", "libreoffice-calc")),
    "art": ("Art studio", "Draw vectors and edit images", ("inkscape", "gimp")),
    "player": ("Media player", "Play local music and video with Parole", ("parole",)),
    "audio": ("Audio editor", "Record and edit locally", ("audacity",)),
    "cpp": ("C and C++", "GCC, G++ and build tools", ("build-essential",)),
    "rust": ("Rust", "Compiler and Cargo", ("rustc", "cargo")),
    "node": ("JavaScript", "Node.js and npm", ("nodejs", "npm")),
    "python": ("Game studio", "Python and SDL with Pygame", ("python3-pygame",)),
    "vault": ("Password vault", "Keep secrets locally with KeePassXC", ("keepassxc",)),
    "inspect": ("File inspection", "Read metadata and check local packages", ("libimage-exiftool-perl", "debsums")),
    "lint": ("ShellCheck", "Check your own shell scripts offline", ("shellcheck",)),
    "luanti": ("Luanti", "Voxel engine for local worlds", ("luanti",)),
    "platform": ("SuperTux", "Offline platform game", ("supertux",)),
    "firefox": ("Firefox ESR", "With MeshTor proxy policies", ("firefox-esr",)),
}

TEMPLATES = {
    "python": ("Python", "main.py", "python3 main.py"),
    "c": ("C", "main.c", "make && ./hello"),
    "game": ("Orbit catch", "orbit.py", "python3 orbit.py"),
    "audit": ("Integrity lab", "verify.py", "python3 verify.py"),
}

PYTHON = '''"""A tiny offline notebook. Edit the list and run python3 main.py."""
tasks = ["Write an idea", "Build a prototype", "Play a game"]
for number, task in enumerate(tasks, 1):
    print(f"{number:02}  {task}")
'''

C = '''#include <stdio.h>

int main(void) {
    puts("Hello, MeshTor!");
    return 0;
}
'''

AUDIT = '''"""A local change-detection exercise using only your own sample."""
from hashlib import sha256
from pathlib import Path

folder = Path(__file__).resolve().parent
actual = sha256((folder / "sample.txt").read_bytes()).hexdigest()
expected = (folder / "baseline.sha256").read_text().strip()
print("Unchanged" if actual == expected else "Changed")
print("Edit sample.txt and run this again.")
print("A digest is useful only with a trusted reference.")
'''


def create_project(root, name, kind):
    if kind not in TEMPLATES or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name):
        raise ValueError("Use 1–40 letters or numbers. Dashes and underscores can follow the first letter.")
    first = not root.exists()
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Projects must be a local folder in your home directory.")
    directory = root / name
    directory.mkdir(mode=0o700)
    label, filename, command = TEMPLATES[kind]
    if kind == "game":
        files = {filename: Path(__file__).with_name("orbit.py").read_text()}
    elif kind == "audit":
        sample = "Original local sample\n"
        files = {filename: AUDIT, "sample.txt": sample,
                 "baseline.sha256": sha256(sample.encode()).hexdigest() + "\n"}
    elif kind == "c":
        files = {filename: C, "Makefile": "hello: main.c\n\ttcc -Wall -o hello main.c\n"}
    else:
        files = {filename: PYTHON}
    files["README.md"] = (f"# {name}\n\n{label} starter. From this folder, run\n\n    {command}\n\n"
                          "Run git init to start local version control. Git commits may include your name and email.\n")
    for item, text in files.items():
        with (directory / item).open("x", encoding="utf-8") as f:
            f.write(text)
            flush_file(f)
    sync_folder(directory)
    sync_folder(root)
    if first:
        sync_folder(root.parent)
    return directory / filename


def digest(path, cancel, progress):
    """Read a regular file once, off the UI thread. Reject a changing source."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Choose a regular file.")
        h = sha256()
        size = 0
        while not cancel.is_set():
            block = os.read(fd, 1 << 20)
            if not block:
                break
            h.update(block)
            size += len(block)
            progress(size, before.st_size)
        if cancel.is_set():
            return None
        after = os.stat(path, follow_symlinks=False)
        if (size != before.st_size or size != after.st_size or before.st_ctime_ns != after.st_ctime_ns
                or before.st_mtime_ns != after.st_mtime_ns
                or not os.path.samestat(before, after)):
            raise ValueError("File changed during verification. Try again.")
        return h.hexdigest()
    finally:
        os.close(fd)


class Indicator:
    """Only poll the local start page. Do not collect page data or network names."""
    token = None

    def request(self, method, path, *args):
        conn = http.client.HTTPConnection("127.0.0.1", 9173, timeout=1)
        try:
            conn.request(method, path, *args)
            reply = conn.getresponse()
            if reply.status != 200:
                raise ConnectionError()
            return reply.read(1024)
        finally:
            conn.close()

    def _status(self, action):
        try:
            if self.token is None:
                html = self.request("GET", "/")
                key = re.search(rb'name="request-key" content="([a-zA-Z0-9_-]{43})"', html)
                if not key:
                    raise ValueError()
                self.token = key.group(1).decode("ascii")
            data = json.loads(self.request("POST", "/api", action,
                              {"Origin": "http://127.0.0.1:9173", "Content-Type": "application/json",
                               "X-MeshTor": self.token}))
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (http.client.HTTPException, OSError, ValueError, RecursionError):
            self.token = None
            return {}

    def read(self):
        data = self._status(b'{"action":"indicator"}')
        return data if type(data.get("peers")) is int else {}

    def gate(self, wait=False):
        data = self._status(b'{"action":"browser-gate","wait":true}' if wait
                            else b'{"action":"browser-gate"}')
        if (set(data) != {"generation", "web", "waiting"}
                or not isinstance(data["generation"], str)
                or not re.fullmatch(r"[a-f0-9]{24}", data["generation"])
                or type(data["web"]) is not bool or type(data["waiting"]) is not bool
                or data["web"] and data["waiting"]):
            return None
        return data


def installed_packs():
    packages = sorted({pkg for _, _, group in PACKS.values() for pkg in group})
    try:
        result = subprocess.run(["/usr/bin/dpkg-query", "-W", "-f=" + r"${Package} ${Architecture} ${db:Status-Status}\n",
                                 *packages], capture_output=True, text=True, timeout=4)
        installed = set()
        for line in result.stdout.splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[2] == "installed":
                name, arch, _ = fields
                installed.add(name if arch in ("all", "amd64") else name + ":" + arch)
        return {key for key, (_, _, group) in PACKS.items() if installed.issuperset(group)}
    except (OSError, subprocess.SubprocessError):
        return set()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in PACKS:
        sys.exit("Unknown software bundle.")
    print("\n".join(PACKS[sys.argv[1]][2]))
