"""One static X11 bitmap. Leave no process, animation or user data behind."""
from math import sin, cos
import random
import re
import subprocess
from tempfile import NamedTemporaryFile


def landscape(width, height):
    stride = (width + 7) // 8
    bits = bytearray(stride * height)

    def point(x, y):
        if 0 <= x < width and 0 <= y < height:
            bits[y * stride + (x >> 3)] |= 1 << (x & 7)

    def line(a, b):
        x, y = a
        dx, dy = b[0] - x, b[1] - y
        n = max(abs(dx), abs(dy), 1)
        for i in range(n):
            point(x + dx*i//n, y + dy*i//n)

    rng = random.Random(43)
    for _ in range(width // 3):
        x, y = rng.randrange(width), rng.randrange(height)
        point(x, y)
        if rng.randrange(10) == 0:
            line((x - 2, y), (x + 3, y))
            line((x, y - 2), (x, y + 3))

    previous = []
    columns = max(36, width//28)
    for j in range(31):
        row = []
        depth = j / 30
        for i in range(-4, columns + 5):
            u = (i/columns - .5) * (1 + depth*.75)
            x = round((.5 + u) * width)
            y = .64 + .49 * depth**1.5 + .07*sin(12*u + depth*6)
            y += .035*cos(27*u - 4*depth) - .1*cos(15*u + depth)
            pos = (x, round(y * height))
            if row:
                line(row[-1], pos)
            if previous and i % 2 == 0:
                line(previous[len(row)], pos)
            row.append(pos)
        previous = row
    yield f"#define mesh_width {width}\n#define mesh_height {height}\nstatic unsigned char mesh_bits[] = {{\n"
    for i in range(0, len(bits), 24):
        yield "0x" + bits[i:i+24].hex(",", 1).replace(",", ",0x") + ",\n"
    yield "};\n"


def apply(runtime):
    try:
        size = subprocess.check_output(["xrandr", "--current"], text=True, timeout=2)
        match = re.search(r"current (\d+) x (\d+)", size)
        if not match:
            return
        width, height = map(int, match.groups())
        if not (480 <= width <= 4096 and 320 <= height <= 2400):
            return
        with NamedTemporaryFile(mode="w", dir=runtime) as bitmap:
            bitmap.writelines(landscape(width, height))
            bitmap.flush()
            subprocess.run(["xsetroot", "-fg", "#452017", "-bg", "#0a0607",
                            "-bitmap", bitmap.name], timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass
