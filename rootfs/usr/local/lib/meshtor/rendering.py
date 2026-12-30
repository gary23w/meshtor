"""A session-local graphics capability hint. Never persist adapter details."""
import os
import subprocess


def detect():
    if os.getenv("MESHTOR_SOFTWARE_RENDERING") == "1":
        return False
    if not any(os.access(f"/dev/dri/renderD{n}", os.R_OK | os.W_OK) for n in range(128, 144)):
        return False
    try:
        result = subprocess.run(["/usr/bin/glxinfo", "-B"], timeout=2,
                                env={**os.environ, "LC_ALL": "C"},
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    lines = {line.strip().lower() for line in result.stdout.splitlines()}
    return (result.returncode == 0 and b"direct rendering: yes" in lines
            and b"accelerated: yes" in lines
            and not any(driver in result.stdout.lower()
                        for driver in (b"llvmpipe", b"softpipe", b"swrast")))


def accelerated():
    return (os.getenv("MESHTOR_ACCELERATED") == "1" and
            os.getenv("MESHTOR_SOFTWARE_RENDERING") != "1" and
            os.getenv("WEBKIT_DISABLE_DMABUF_RENDERER") != "1")
