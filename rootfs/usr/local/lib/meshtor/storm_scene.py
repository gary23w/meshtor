"""Meridian Storm. A reflected city, elevated rail, traffic and blowing rain."""
from array import array
from ctypes import CDLL, POINTER, c_float, c_uint, c_uint32, c_void_p, addressof
import mmap
from math import cos, pi, sin
from pathlib import Path
from time import perf_counter_ns, thread_time_ns

try:
    from resource import RUSAGE_THREAD, getrusage
except ImportError:
    getrusage = None

from meridian import BLUE, DARK, GOLD, PINK, STEEL, Flythrough, Mesh, SECTORS, district, interceptor
from rain import FrameLog

TRAFFIC = 384
PARTICLES = 24_576
CELLS = 256 ** 3
FIELD_MIB = CELLS * 4 // 2**20
STREAM_BYTES = PARTICLES * 8 * 4


class StormMesh(Mesh):
    """Keep two-sided sheets apart from the closed, outward-wound boxes."""
    def __init__(self):
        super().__init__()
        self.boxes = Mesh()

    def box(self, *args, **kwargs):
        self.boxes.box(*args, **kwargs)

    def finish(self):
        self.open_count = len(self.data)//10
        self.data.extend(self.boxes.data)
        del self.boxes
        return self


def storm_models():
    city = district(StormMesh())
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
    ship = interceptor(StormMesh()).finish()
    return ((city.finish(), SECTORS), (ship, 1), (ship, TRAFFIC), (streak, PARTICLES))


def workload(runs):
    # The main pass draws everything. Only the solid geometry is mirrored.
    triangles = [count * copies // 3 for _, count, copies in runs]
    return sum(triangles) + sum(triangles[:3])


def wind_field():
    # The field is densely populated once, then sampled in a scattered
    # pattern every frame. Ask for large pages only for this mapping.
    # Allocation remains private and works on ordinary pages too.
    cells = c_uint32 * CELLS
    if hasattr(mmap, "MADV_HUGEPAGE") and hasattr(mmap.mmap, "madvise"):
        try:
            region = mmap.mmap(-1, CELLS * 4, flags=mmap.MAP_ANONYMOUS | mmap.MAP_PRIVATE)
        except (AttributeError, OSError, ValueError):
            return cells()
        try:
            region.madvise(mmap.MADV_HUGEPAGE)
        except (OSError, ValueError):
            pass
        # The ctypes array owns a memoryview until release_weather().
        return cells.from_buffer(region)
    return cells()


class Wind:
    def __init__(self, library=None):
        engine = CDLL(str(library or Path(__file__).with_name("storm.so")))
        engine.storm_seed.argtypes = [POINTER(c_uint32), c_uint]
        engine.storm_sample.argtypes = [POINTER(c_uint32), c_uint, POINTER(c_float), c_uint, c_float]
        self.sample = engine.storm_sample
        self.field = wind_field()
        if not engine.storm_seed(self.field, CELLS):
            raise RuntimeError("Weather field unavailable")
        self.drops = (c_float * (8 * PARTICLES))()

    def step(self, elapsed):
        if self.sample(self.field, CELLS, self.drops, PARTICLES, elapsed) != PARTICLES:
            raise RuntimeError("Weather simulation failed")
        return c_void_p(addressof(self.drops))


class ScreenTimer:
    """Opt-in GPU elapsed time for the final pass, preserving frame numbers."""
    def __init__(self, gl):
        self.gl = gl
        if int(gl.glGetQueryiv(gl.GL_TIME_ELAPSED, gl.GL_QUERY_COUNTER_BITS)) < 32:
            raise RuntimeError("A 32-bit or wider OpenGL elapsed timer is required")
        self.ids = tuple(int(q) for q in gl.glGenQueries(32))
        self.pending = [None] * len(self.ids)
        self.ns = array("q")

    def collect(self, slot):
        frame = self.pending[slot]
        if frame is None:
            return True
        g, query = self.gl, self.ids[slot]
        if not g.glGetQueryObjectiv(query, g.GL_QUERY_RESULT_AVAILABLE):
            return False
        # The unsigned 32-bit API clamps a longer interval to UINT_MAX.
        # A clipped value or zero from a stub driver is not a timing.
        value = int(g.glGetQueryObjectuiv(query, g.GL_QUERY_RESULT))
        if 0 < value < 0xffffffff:
            self.ns[frame] = value
        self.pending[slot] = None
        return True

    def draw(self):
        g = self.gl
        frame = len(self.ns)
        slot = frame % len(self.ids)
        self.ns.append(-1)
        # Only poll a query when reusing its slot. Always submit the draw,
        # even when the driver has not returned an earlier timing yet.
        if not self.collect(slot):
            g.glDrawArrays(g.GL_TRIANGLES, 0, 3)
            return
        g.glBeginQuery(g.GL_TIME_ELAPSED, self.ids[slot])
        try:
            g.glDrawArrays(g.GL_TRIANGLES, 0, 3)
        finally:
            g.glEndQuery(g.GL_TIME_ELAPSED)
        self.pending[slot] = frame

    def finish(self, frames):
        # Called only after the existing final glFinish, outside scoring.
        try:
            for slot in range(len(self.ids)):
                self.collect(slot)
        finally:
            self.gl.glDeleteQueries(len(self.ids), (c_uint * len(self.ids))(*self.ids))
        if not 0 < frames <= len(self.ns):
            raise RuntimeError("GPU query count does not cover the measured frames")
        measured = self.ns[-frames:]
        if max(measured) < 0:
            raise RuntimeError("No valid OpenGL elapsed times")
        return measured


class Storm(Flythrough):
    flat_normals = True
    overlap = True

    def presented(self, swap_us, target):
        # Some drivers wait inside swap, others at the next fence. Spend
        # an extra flush only if the two together used a quarter of a frame.
        self.overlap = (self.cost[0] + swap_us) * target >= 250_000

    def first_target(self):
        return self.mirror

    def shader_config(self):
        return "#define STORM\n"

    def models(self):
        models = storm_models()
        self.sheets = [mesh.open_count for mesh, _ in models[:3]]
        return models

    def extra_programs(self, program):
        self.drops = program("DROP_VERTEX", "DROP_SURFACE")

    def __init__(self, gl, scale):
        super().__init__(gl, scale)
        # Only the virtual path showed substantial previous-frame waits.
        # Native drivers keep their existing submission order.
        self.stream_wait = self.kind == "Virtual GPU"
        self.wind = None
        self.physics = FrameLog(2)
        self.stages = FrameLog(11)
        self.usage = FrameLog(6)
        self.reflection = gl.glGenTextures(1)
        self.mirror = gl.glGenFramebuffers(1)
        self.mirrored = gl.glGetUniformLocation(self.city, "mirrorPass")
        gl.glUseProgram(self.city)
        gl.glUniform1i(gl.glGetUniformLocation(self.city, "wetRoad"), 1)
        # The two city passes do not consume the 768 KiB instance stream.
        # Keep that binding and the streak shader off the solid geometry.
        self.aspect = gl.glGetUniformLocation(self.drops, "aspect")
        self.drop_vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(self.drop_vao)
        gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, self.indices)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.vertices)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, gl.GL_FLOAT, False, 40, c_void_p(0))
        self.stream = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.stream)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, STREAM_BYTES, None, gl.GL_STREAM_DRAW)
        for index, offset in ((3, 0), (4, 16)):
            gl.glEnableVertexAttribArray(index)
            gl.glVertexAttribPointer(index, 4, gl.GL_FLOAT, False, 32, c_void_p(offset))
            gl.glVertexAttribDivisor(index, 1)
        gl.glBindVertexArray(self.vao)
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
            self.physics.clear()
            self.overlap = True

    def draw(self, width, height, elapsed):
        self.start_weather()
        self.aspect_ratio = width/height
        self.elapsed = elapsed
        if self.trace:
            if getrusage:
                previous = getrusage(RUSAGE_THREAD)
            cpu = thread_time_ns()
        super().draw(width, height, elapsed)
        if self.trace:
            end = perf_counter_ns()
            # A driver call can sleep. These are CPU-side timings, not GPU
            # timestamps. Avoid query readbacks on the measured path.
            work = max(0, (thread_time_ns()-cpu)//1000-self.weather_cpu)
            if getrusage:
                now = getrusage(RUSAGE_THREAD)
                self.usage.append((round((now.ru_utime-previous.ru_utime)*1e6),
                                   round((now.ru_stime-previous.ru_stime)*1e6),
                                   now.ru_minflt-previous.ru_minflt, now.ru_majflt-previous.ru_majflt,
                                   now.ru_nvcsw-previous.ru_nvcsw, now.ru_nivcsw-previous.ru_nivcsw))
            marks = (*self.marks, *self.present_marks, end)
            spans = tuple((b-a)//1000 for a, b in zip(marks, marks[1:]))
            setup = max(0, self.cost[1]+self.stream_wait_us-sum(spans))
            # Physics is timed separately, but is already part of self.cost.
            self.stages.append((setup, *spans[:3], *spans[4:], work))

    def update_weather(self):
        start = perf_counter_ns()
        cpu = thread_time_ns()
        self.positions = self.wind.step(self.elapsed)
        self.weather_cpu = (thread_time_ns()-cpu)//1000
        self.physics.append((self.weather_cpu, (perf_counter_ns()-start)//1000))

    def draw_solids(self, reflected):
        g = self.gl
        g.glUniform1i(self.mirrored, int(reflected))
        # The camera looks down +Z. Reflection reverses the winding.
        # Cull only sealed volumes. Leave wings, gates and turbines two-sided.
        g.glEnable(g.GL_CULL_FACE)
        g.glCullFace(g.GL_BACK if reflected else g.GL_FRONT)
        for group, offset in enumerate(self.sheets):
            start, count, copies = self.runs[group]
            g.glUniform1i(self.group, group)
            g.glDrawElementsInstanced(g.GL_TRIANGLES, count-offset, g.GL_UNSIGNED_SHORT,
                                      c_void_p((start+offset)*2), copies)
        g.glDisable(g.GL_CULL_FACE)
        for group, count in enumerate(self.sheets):
            start, _, copies = self.runs[group]
            g.glUniform1i(self.group, group)
            g.glDrawElementsInstanced(g.GL_TRIANGLES, count, g.GL_UNSIGNED_SHORT,
                                      c_void_p(start*2), copies)

    def draw_models(self):
        g = self.gl
        if self.trace:
            t0 = perf_counter_ns()
        g.glActiveTexture(g.GL_TEXTURE1)
        g.glBindTexture(g.GL_TEXTURE_2D, 0)
        g.glEnable(g.GL_CLIP_DISTANCE0)
        self.draw_solids(True)
        g.glDisable(g.GL_CLIP_DISTANCE0)
        if self.trace:
            t1 = perf_counter_ns()
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
        g.glClear(g.GL_COLOR_BUFFER_BIT | g.GL_DEPTH_BUFFER_BIT)
        g.glBindTexture(g.GL_TEXTURE_2D, self.reflection)
        g.glActiveTexture(g.GL_TEXTURE0)
        self.draw_solids(False)
        g.glCullFace(g.GL_BACK)
        if self.trace:
            t2 = perf_counter_ns()
        # Both views are independent of this frame's drops. Start their GPU
        # work while we sample the wind, keeping a single frame in flight.
        if self.overlap:
            g.glFlush()
        if self.trace:
            t3 = perf_counter_ns()
        self.update_weather()
        # Both views run in the same GL command stream as the previous
        # composite. Only the mutable instance upload needs a CPU wait.
        before = self.wait_ns
        if self.stream_wait:
            self.finish_previous()
        if self.trace:
            self.stream_wait_us = (self.wait_ns-before)//1000
            t4 = perf_counter_ns()
        g.glBindBuffer(g.GL_ARRAY_BUFFER, self.stream)
        # Flythrough has waited for the last frame to stop using this buffer.
        g.glBufferSubData(g.GL_ARRAY_BUFFER, 0, STREAM_BYTES, self.positions)
        if self.trace:
            t5 = perf_counter_ns()
        g.glEnable(g.GL_BLEND)
        g.glBlendFuncSeparate(g.GL_SRC_ALPHA, g.GL_ONE, g.GL_ZERO, g.GL_ONE)
        g.glDepthMask(False)
        g.glUseProgram(self.drops)
        g.glUniform1f(self.aspect, self.aspect_ratio)
        g.glBindVertexArray(self.drop_vao)
        start, count, copies = self.runs[3]
        g.glDrawElementsInstanced(g.GL_TRIANGLES, count, g.GL_UNSIGNED_SHORT,
                                  c_void_p(start*2), copies)
        g.glBindVertexArray(self.vao)
        g.glDepthMask(True)
        g.glDisable(g.GL_BLEND)
        if self.trace:
            self.marks = t0, t1, t2, t3, t4, t5, perf_counter_ns()

    def report_weather(self, intervals):
        # Draws before the first measured present are warmup. No file reads,
        # sorting or log writes on the measured frame path.
        steps = list(self.physics)[-len(intervals):]
        if not steps or len(steps) != len(intervals):
            return
        worst = max(range(len(intervals)), key=intervals.__getitem__)
        if self.screen_timer is not None:
            elapsed = self.screen_timer.finish(len(intervals))
            self.screen_timer = None
            print("Storm screen GPU samples", sum(n > 0 for n in elapsed), "of", len(elapsed),
                  "at longest frame", worst+1, "ns", elapsed[worst], flush=True)
            print("Storm screen GPU ns (-1 unavailable)", *elapsed, flush=True)
        print("Storm weather at longest frame", worst+1, "CPU/wall µs", *steps[worst], flush=True)
        if self.trace and len(self.stages) >= len(intervals):
            stages = list(self.stages)[-len(intervals):]
            usage = list(self.usage)[-len(intervals):]
            print("Storm submit µs setup/mirror/city/kick/upload/drops/rebind/state/screen/fence, draw CPU incl fence at longest frame",
                  worst+1, *stages[worst], flush=True)
            for label, times in zip(("setup", "mirror", "city", "kick", "upload", "drops", "rebind",
                                     "state", "screen", "fence"), zip(*stages)):
                values = sorted(times)
                print("Storm submit", label, "wall µs median/p95/max", values[len(values)//2],
                      values[(95*len(values)-1)//100], values[-1], flush=True)
            # A CPU outlier can hide a different stall in the next frame.
            # Keep the secondary outliers and their chronological indices.
            for i in sorted(range(len(intervals)), key=intervals.__getitem__, reverse=True)[:8]:
                print("Storm frame", i+1, "interval/weather CPU/wall/setup/mirror/city/kick/upload/drops/rebind/state/screen/fence/draw CPU µs",
                      round(1000*intervals[i]), *steps[i], *stages[i], flush=True)
                if len(usage) == len(intervals):
                    print("Storm thread", i+1, "user/sys µs, minor/major faults, voluntary/involuntary switches",
                          *usage[i], flush=True)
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
        self.physics.clear()
        self.stages.clear()
        self.usage.clear()
