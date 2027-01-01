"""Meridian Storm. A reflected city, elevated rail, traffic and blowing rain."""
from ctypes import CDLL, POINTER, c_float, c_uint, c_uint32, c_void_p, addressof
from math import cos, pi, sin
from pathlib import Path
from time import perf_counter_ns, thread_time_ns

from meridian import BLUE, DARK, GOLD, PINK, STEEL, Flythrough, Mesh, SECTORS, district, interceptor

TRAFFIC = 384
PARTICLES = 24_576
CELLS = 256 ** 3
FIELD_MIB = CELLS * 4 // 2**20
STREAM_BYTES = PARTICLES * 8 * 4


def storm_models():
    city = district()
    for s in (-1, 1):
        # Suspended guide rails with illuminated ribs, sleepers and pylons.
        for level in range(2):
            x = s*(15.5 + 18*level)
            y = 8.5 + 12*level
            edge = PINK if level == (s > 0) else BLUE
            for offset in (-1, 1):
                city.box(x+offset, y, 24, .34, .45, 48, STEEL)
                city.box(x+offset, y-.27, 24, .18, .09, 48, edge, 2)
            for j in range(24):
                z = j*2+1
                city.box(x, y+.25, z, 2.85, .16, .41, DARK)
                city.box(x-1.32*s, y+.22, z, .16, .19, .39, GOLD, 2)
            for j in range(4):
                z = 6+j*12
                city.box(x, y*.5-4, z, .85, y+8, 1, STEEL)
                city.box(x-s*.44, y-2, z, .09, 2, .53, edge, 2)
        # Articulated turbine rims on the outer shoulders of each tunnel.
        for z in (9, 34):
            def point(i, radius, depth):
                a = i*pi/32
                return (s*(12.6 + depth), 4.6+radius*cos(a), z+radius*sin(a))

            for i in range(64):
                for inner, outer, depth, ink, material in (
                        (3.27, 4, 0, STEEL, 0), (3.32, 3.41, -.04, BLUE, 2),
                        (3.79, 3.92, -.04, GOLD if i % 4 else DARK, 2)):
                    city.face(point(i, inner, depth), point(i+1, inner, depth),
                              point(i+1, outer, depth), point(i, outer, depth), ink, material)
                city.face(point(i, 3.27, 0), point(i, 3.27, 1.6),
                          point(i+1, 3.27, 1.6), point(i+1, 3.27, 0), DARK)
                if i % 2 == 0:
                    city.face(point(i, .65, .15), point(i+2, .65, .26),
                              point(i+4, 3.21, .63), point(i+3, 3.21, .12), STEEL)
    streak = Mesh()
    streak.face((-1,0,0), (1,0,0), (1,1,0), (-1,1,0), BLUE, 6)
    ship = interceptor()
    return ((city, SECTORS), (ship, 1), (ship, TRAFFIC), (streak, PARTICLES))


def workload(runs):
    # The main pass draws everything. Only the solid geometry is mirrored.
    triangles = [count * copies // 3 for _, count, copies in runs]
    return sum(triangles) + sum(triangles[:3])


class Wind:
    def __init__(self, library=None):
        engine = CDLL(str(library or Path(__file__).with_name("storm.so")))
        engine.storm_seed.argtypes = [POINTER(c_uint32), c_uint]
        engine.storm_sample.argtypes = [POINTER(c_uint32), c_uint, POINTER(c_float), c_uint, c_float]
        self.sample = engine.storm_sample
        self.field = (c_uint32 * CELLS)()
        if not engine.storm_seed(self.field, CELLS):
            raise RuntimeError("Weather field unavailable")
        self.drops = (c_float * (8 * PARTICLES))()

    def step(self, elapsed):
        if self.sample(self.field, CELLS, self.drops, PARTICLES, elapsed) != PARTICLES:
            raise RuntimeError("Weather simulation failed")
        return c_void_p(addressof(self.drops))


class Storm(Flythrough):
    def shader_config(self):
        return "#define STORM\n"

    def models(self):
        return storm_models()

    def __init__(self, gl, scale):
        super().__init__(gl, scale)
        self.wind = None
        self.physics = []
        self.reflection = gl.glGenTextures(1)
        self.mirror = gl.glGenFramebuffers(1)
        self.mirrored = gl.glGetUniformLocation(self.city, "mirrorPass")
        gl.glUseProgram(self.city)
        gl.glUniform1i(gl.glGetUniformLocation(self.city, "wetRoad"), 1)
        self.stream = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.stream)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, STREAM_BYTES, None, gl.GL_STREAM_DRAW)
        for index, offset in ((3, 0), (4, 16)):
            gl.glEnableVertexAttribArray(index)
            gl.glVertexAttribPointer(index, 4, gl.GL_FLOAT, False, 32, c_void_p(offset))
            gl.glVertexAttribDivisor(index, 1)
        print("Storm triangles per frame", workload(self.runs), "vehicles", TRAFFIC+1,
              "drops", PARTICLES, "wind MiB", FIELD_MIB, "stream bytes", STREAM_BYTES, flush=True)

    def resize(self, w, h):
        super().resize(w, h)
        g = self.gl
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.mirror)
        g.glBindTexture(g.GL_TEXTURE_2D, self.reflection)
        g.glTexImage2D(g.GL_TEXTURE_2D, 0, g.GL_RGBA8, w, h, 0, g.GL_RGBA, g.GL_UNSIGNED_BYTE, None)
        for target in (g.GL_TEXTURE_MIN_FILTER, g.GL_TEXTURE_MAG_FILTER):
            g.glTexParameteri(g.GL_TEXTURE_2D, target, g.GL_LINEAR)
        for target in (g.GL_TEXTURE_WRAP_S, g.GL_TEXTURE_WRAP_T):
            g.glTexParameteri(g.GL_TEXTURE_2D, target, g.GL_CLAMP_TO_EDGE)
        g.glFramebufferTexture2D(g.GL_FRAMEBUFFER, g.GL_COLOR_ATTACHMENT0, g.GL_TEXTURE_2D, self.reflection, 0)
        # The two views run in sequence, so the depth allocation can be shared.
        g.glFramebufferRenderbuffer(g.GL_FRAMEBUFFER, g.GL_DEPTH_ATTACHMENT, g.GL_RENDERBUFFER, self.depth)
        if g.glCheckFramebufferStatus(g.GL_FRAMEBUFFER) != g.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("No mirror framebuffer")
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)

    def start_weather(self):
        if self.wind is None:
            available = next((int(row.split()[1]) for row in Path("/proc/meminfo").read_text().splitlines()
                              if row.startswith("MemAvailable:")), None)
            if available is not None and available < (FIELD_MIB+64)*1024:
                raise MemoryError
            self.wind = Wind()
            self.physics = []

    def draw(self, width, height, elapsed):
        self.start_weather()
        start = perf_counter_ns()
        cpu = thread_time_ns()
        self.positions = self.wind.step(elapsed)
        active = (thread_time_ns()-cpu)//1000
        cost = (perf_counter_ns()-start)//1000
        super().draw(width, height, elapsed)
        self.physics.append((active, cost))
        self.cost = self.cost[0], self.cost[1]+cost

    def draw_models(self):
        g = self.gl
        g.glBindBuffer(g.GL_ARRAY_BUFFER, self.stream)
        # Flythrough waits for the preceding frame's fence before drawing.
        # Reuse the allocation while still streaming all 768 KiB every frame.
        g.glBufferSubData(g.GL_ARRAY_BUFFER, 0, STREAM_BYTES, self.positions)
        g.glActiveTexture(g.GL_TEXTURE1)
        g.glBindTexture(g.GL_TEXTURE_2D, 0)
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.mirror)
        g.glClear(g.GL_COLOR_BUFFER_BIT | g.GL_DEPTH_BUFFER_BIT)
        g.glUniform1i(self.mirrored, 1)
        super().draw_models(range(3))
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
        g.glClear(g.GL_DEPTH_BUFFER_BIT)
        g.glBindTexture(g.GL_TEXTURE_2D, self.reflection)
        g.glActiveTexture(g.GL_TEXTURE0)
        g.glUniform1i(self.mirrored, 0)
        super().draw_models(range(3))
        g.glEnable(g.GL_BLEND)
        g.glBlendFuncSeparate(g.GL_SRC_ALPHA, g.GL_ONE, g.GL_ZERO, g.GL_ONE)
        g.glDepthMask(False)
        super().draw_models((3,))
        g.glDepthMask(True)
        g.glDisable(g.GL_BLEND)

    def report_weather(self, intervals):
        # Draws before the first measured present are warmup. No file reads,
        # sorting or log writes on the measured frame path.
        steps = self.physics[-len(intervals):]
        if not steps or len(steps) != len(intervals):
            return
        worst = max(range(len(intervals)), key=intervals.__getitem__)
        print("Storm weather at longest frame", worst+1, "CPU/wall µs", *steps[worst], flush=True)
        for name, samples in zip(("CPU", "wall"), zip(*steps)):
            values = sorted(samples)
            print("Storm physics", name, "µs median/p95/max", values[len(values)//2],
                  values[(95*len(values)-1)//100], values[-1], "steps", len(values), flush=True)
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    print("Storm process peak RSS KiB", int(line.split()[1]), flush=True)
                    break
        except (OSError, IndexError, ValueError):
            pass

    def release_weather(self):
        self.wind = self.positions = None
        self.physics = []
