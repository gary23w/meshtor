"""Meridian. A deterministic chase above a city, built from compact mesh batches."""
from array import array
from ctypes import c_void_p
from math import cos, sin, pi, sqrt
from pathlib import Path
from struct import iter_unpack
from time import perf_counter_ns

SECTORS, TRAFFIC = 26, 96


class Mesh:
    """Interleaved position, flat normal, pigment and material number."""
    def __init__(self):
        self.data = array("f")

    def face(self, a, b, c, d, color, material=0):
        x, y, z = (p-q for p, q in zip(b, a))
        u, v, w = (p-q for p, q in zip(c, a))
        norm = (y*w-z*v, z*u-x*w, x*v-y*u)
        mag = sqrt(sum(q*q for q in norm))
        normal = tuple(q/mag for q in norm)
        for pos in ((a, b, c, a, c, d) if d is not None else (a, b, c)):
            self.data.extend((*pos, *normal, *color, material))

    def box(self, x, y, z, width, height, depth, color, material=0):
        l, r = x-width/2, x+width/2
        b, t = y-height/2, y+height/2
        f, k = z-depth/2, z+depth/2
        points = ((l,b,f), (r,b,f), (r,t,f), (l,t,f), (l,b,k), (r,b,k), (r,t,k), (l,t,k))
        for indices in ((0,3,2,1), (4,5,6,7), (0,4,7,3), (1,2,6,5), (3,7,6,2), (0,1,5,4)):
            self.face(*(points[i] for i in indices), color, material)


BLUE = (.06, .81, 1.)
GOLD = (1., .44, .12)
PINK = (1., .11, .37)
STEEL = (.21, .25, .34)
DARK = (.055, .075, .135)


def district(m=None):
    if m is None:
        m = Mesh()
    # Consecutive tiles share endpoints, even through banked sections.
    for n in range(6):
        z = n*8
        m.face((-9,0,z), (-9,0,z+8), (9,0,z+8), (9,0,z), DARK, 1)
        for s in (-1, 1):
            m.box(s*9, .18, z+4, .52, .67, 8, STEEL)
            m.box(s*8.7, .405, z+4, .09, .12, 7.94, BLUE, 2)
            m.box(s*8.9, .61, z+2, .23, .25, .31, GOLD, 2)
    for s in (-1, 1):
        # A multi-layer skyline. The shader varies each tower's height,
        # lights and silhouette with its absolute block index.
        for j in range(4):
            for k in range(3):
                x, z = s*(23+j*23+3*sin(k*5+j)), 8+16*k
                w = 10+2*((k+j) % 3)
                m.box(x, 1, z, w, 2, 12, DARK, 3)
                m.box(x, 2.07, z, w*.74, .14, 8, STEEL, 3)
                m.box(x, 2.18, z, .24, .19, .24, STEEL, 3)
                m.box(x, 2.29, z, .33, .025, .33, PINK, 4)
                m.box(x-s*(w*.5+.04), 1.47, z, .12, .89, .24, PINK if k%2 else BLUE, 4)
                m.box(x, 1.93, z, w+.12, .023, 12.1, BLUE if j%2 else GOLD, 4)
        m.box(s*11, -12, 22, 1.5, 44, 2, STEEL)
        m.box(s*10.2, 5, 21, .24, 10, .24, BLUE, 2)
        # Radial segments on the crown of each elevated transit gate.
        for n in range(12):
            a, b = n*pi/24, (n+1)*pi/24
            def point(angle, radius, z):
                return (s*radius*cos(angle), 7+radius*sin(angle), z)
            for r, outer, z, color, material in ((10.4, 11.9, 21, STEEL, 0),
                                                   (10.47, 10.72, 20.96, GOLD, 2)):
                m.face(point(a,r,z), point(a,outer,z), point(b,outer,z), point(b,r,z), color, material)
            m.face(point(a,10.4,21), point(b,10.4,21), point(b,10.4,23), point(a,10.4,23), DARK)
        m.box(s*10.3, 7, 21, 1.8, 1.6, 1.2, DARK)
        for k in range(3):
            m.box(s*10.3, 6.57+k*.4, 20.36, 1.2, .12, .06, PINK, 2)
    return m


def interceptor(m=None):
    if m is None:
        m = Mesh()
    shell = (.68, .72, .78)
    for s in (-1, 1):
        # Swept wings, spine, tinted cockpit and two vectored nacelles.
        wing = (s*2.18, -.06, -1.17)
        m.face((0,.08,1.8), wing, (s*.32,.12,-.92), None, shell)
        m.face((0,-.18,1.7), (s*.3,-.20,-.94), wing, None, STEEL)
        m.face((s*.32,.12,-.92), wing, (s*.3,-.20,-.94), None, DARK)
        m.face((0,.35,.8), (s*.48,0,.22), (s*.40,.21,-.91), (0,.49,-.42), STEEL)
        m.face((0,.49,-.42), (s*.40,.21,-.91), (s*.3,-.2,-.94), (0,-.22,-1.04), DARK)
        m.face((0,.38,1.12), (s*.32,.26,.03), (s*.27,.38,-.38), (0,.58,-.25), (.09,.42,.56))
        m.face((0,.58,-.25), (s*.27,.38,-.38), (0,.46,-.68), None, (.05,.25,.37))
        m.face((s*1.19,.02,.12), (s*1.48,.72,-1.36), (s*1.2,.03,-.95), None, shell)
        m.box(s*1.09, .025, -.54, .43, .36, 1.36, STEEL)
        m.box(s*1.09, .02, -1.24, .53, .4, .18, DARK)
        m.box(s*1.09, .02, -1.35, .4, .22, .06, BLUE, 2)
        m.box(s*1.09, .02, -1.39, .32, .055, .035, (.88,1.,1.), 2)
        m.box(s*1.09, .22, -.46, .18, .045, 1.16, GOLD, 2)
        m.box(s*1.79, -.04, -1.12, .56, .055, .1, PINK, 2)
        for i in range(3):
            m.box(s*1.09, .01, -1.47-.055*i, .32-.05*i, .075, .032, BLUE, 2)
    m.box(0,.18,-.98,.52,.049,.11,PINK,2)
    return m


def batches():
    return ((district(), SECTORS), (interceptor(), 1), (interceptor(), TRAFFIC))


def indexed(models, *, flat_normals=False):
    """Share identical corners, preserving hard edges, face order and materials."""
    vertices, indices = bytearray(), array("H")
    corners, runs = {}, []
    for mesh, copies in models:
        start = len(indices)
        # Storm's fragment shader uses the last vertex's flat normal.
        # Reuse a corner at the same position with the same material for
        # the other two. Keep every provoking vertex byte-for-byte intact.
        if flat_normals:
            provoking = {p + ink: p + n + ink
                         for p, n, ink in iter_unpack("80x12s12s16s", mesh.data)}
        for i, (corner,) in enumerate(iter_unpack("40s", mesh.data)):
            if flat_normals and i % 3 != 2:
                corner = provoking.get(corner[:12] + corner[24:], corner)
            index = corners.get(corner)
            if index is None:
                index = corners[corner] = len(corners)
                vertices.extend(corner)
            indices.append(index)
        runs.append((start, len(indices) - start, copies))
    return bytes(vertices), indices, runs


class Flythrough:
    """Render the same geometry at each resolution. Never adapt the test mid-run."""
    prepared = None
    trace = False
    screen_timer = None
    flat_normals = False
    stream_wait = False

    def models(self):
        return batches()

    def shader_config(self):
        return ""

    def __init__(self, gl, scale):
        from OpenGL.GL import shaders
        from rain import renderer_type
        self.gl, self.scale = gl, scale
        self.fence, self.extent = None, None
        self.double_buffer = bool(gl.glGetBooleanv(gl.GL_DOUBLEBUFFER))
        self.kind = renderer_type(gl.glGetString(gl.GL_RENDERER).decode("ascii", "replace"))
        src = self.shader_config() + Path(__file__).with_suffix(".glsl").read_text()
        def program(vert, frag):
            def shader(which, target):
                return shaders.compileShader("#version 330 core\n#define "+which+"\n"+src, target)
            return shaders.compileProgram(shader(vert, gl.GL_VERTEX_SHADER), shader(frag, gl.GL_FRAGMENT_SHADER))
        self.city = program("VERTEX", "SURFACE")
        self.post = program("SCREEN", "COMPOSITE")
        self.extra_programs(program)
        self.vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(self.vao)
        if self.flat_normals:
            gl.glProvokingVertex(gl.GL_LAST_VERTEX_CONVENTION)
        data, indices, self.runs = indexed(self.models(), flat_normals=self.flat_normals)
        self.vertices = gl.glGenBuffers(1)
        self.indices = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.vertices)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, len(data), data, gl.GL_STATIC_DRAW)
        gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, self.indices)
        gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, len(indices)*indices.itemsize,
                        indices.tobytes(), gl.GL_STATIC_DRAW)
        for loc, count, offset in ((0,3,0), (1,3,12), (2,4,24)):
            gl.glEnableVertexAttribArray(loc)
            gl.glVertexAttribPointer(loc, count, gl.GL_FLOAT, False, 40, c_void_p(offset))
        self.view = gl.glGetUniformLocation(self.city, "view")
        self.group = gl.glGetUniformLocation(self.city, "groupID")
        self.light = gl.glGetUniformLocation(self.post, "view")
        self.fbo = gl.glGenFramebuffers(1)
        self.texture = gl.glGenTextures(1)
        self.depth = gl.glGenRenderbuffers(1)
        self.cost = (0, 0)
        if not self.shader_config():
            print("Meridian triangles per frame", sum(n*k//3 for _,n,k in self.runs), flush=True)

    def extra_programs(self, program):
        pass

    def resize(self, w, h):
        g = self.gl
        if w*h > 8388608:
            raise ValueError("Reduce render scale or window size")
        g.glBindTexture(g.GL_TEXTURE_2D, self.texture)
        g.glTexImage2D(g.GL_TEXTURE_2D, 0, g.GL_RGBA8, w, h, 0, g.GL_RGBA, g.GL_UNSIGNED_BYTE, None)
        for target in (g.GL_TEXTURE_MIN_FILTER, g.GL_TEXTURE_MAG_FILTER):
            g.glTexParameteri(g.GL_TEXTURE_2D, target, g.GL_LINEAR)
        for target in (g.GL_TEXTURE_WRAP_S, g.GL_TEXTURE_WRAP_T):
            g.glTexParameteri(g.GL_TEXTURE_2D, target, g.GL_CLAMP_TO_EDGE)
        g.glFramebufferTexture2D(g.GL_FRAMEBUFFER, g.GL_COLOR_ATTACHMENT0, g.GL_TEXTURE_2D, self.texture, 0)
        g.glBindRenderbuffer(g.GL_RENDERBUFFER, self.depth)
        g.glRenderbufferStorage(g.GL_RENDERBUFFER, g.GL_DEPTH_COMPONENT24, w, h)
        g.glFramebufferRenderbuffer(g.GL_FRAMEBUFFER, g.GL_DEPTH_ATTACHMENT, g.GL_RENDERBUFFER, self.depth)
        if g.glCheckFramebufferStatus(g.GL_FRAMEBUFFER) != g.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("No color and depth target")
        self.extent = (w, h)
        print("Meridian scene pixels", w, h, flush=True)

    def prepare(self, width, height):
        # Offscreen color and depth must be cleared after binding the FBO.
        pass

    def first_target(self):
        return self.fbo

    def draw_models(self, groups=None):
        g = self.gl
        for group in (range(len(self.runs)) if groups is None else groups):
            start, count, copies = self.runs[group]
            g.glUniform1i(self.group, group)
            g.glDrawElementsInstanced(g.GL_TRIANGLES, count, g.GL_UNSIGNED_SHORT,
                                      c_void_p(start*2), copies)

    def finish_previous(self):
        g = self.gl
        if self.fence is not None:
            begin = perf_counter_ns()
            result = g.glClientWaitSync(self.fence, g.GL_SYNC_FLUSH_COMMANDS_BIT, 1_000_000_000)
            g.glDeleteSync(self.fence)
            self.fence = None
            if result not in (g.GL_ALREADY_SIGNALED, g.GL_CONDITION_SATISFIED):
                raise RuntimeError("Meridian GPU timeout")
            self.wait_ns += perf_counter_ns()-begin

    def draw(self, width, height, elapsed):
        g = self.gl
        w, h = max(1, width*self.scale//100), max(1, height*self.scale//100)
        begin = perf_counter_ns()
        self.wait_ns = 0
        if not self.stream_wait or self.extent != (w,h):
            self.finish_previous()
        old = 0 if self.private else int(g.glGetIntegerv(g.GL_DRAW_FRAMEBUFFER_BINDING))
        g.glActiveTexture(g.GL_TEXTURE0)
        if self.extent != (w,h):
            g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
            self.resize(w,h)
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.first_target())
        g.glViewport(0,0,w,h)
        g.glDisable(g.GL_BLEND)
        g.glEnable(g.GL_DEPTH_TEST)
        g.glClearColor(0,0,0,0)
        g.glClear(g.GL_COLOR_BUFFER_BIT | g.GL_DEPTH_BUFFER_BIT)
        g.glBindVertexArray(self.vao)
        g.glUseProgram(self.city)
        g.glUniform2f(self.view, elapsed, width/height)
        self.draw_models()
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, old)
        if self.trace:
            rebound = perf_counter_ns()
        g.glViewport(0,0,width,height)
        g.glDisable(g.GL_DEPTH_TEST)
        g.glUseProgram(self.post)
        g.glUniform2f(self.light, elapsed, width/height)
        g.glBindTexture(g.GL_TEXTURE_2D, self.texture)
        if self.trace:
            drawable = perf_counter_ns()
        if self.screen_timer is None:
            g.glDrawArrays(g.GL_TRIANGLES, 0, 3)
        else:
            self.screen_timer.draw()
        if self.trace:
            self.present_marks = rebound, drawable, perf_counter_ns()
        if self.fence is not None:
            raise RuntimeError("Previous frame fence still pending")
        self.fence = g.glFenceSync(g.GL_SYNC_GPU_COMMANDS_COMPLETE, 0)
        self.cost = (self.wait_ns//1000, (perf_counter_ns()-begin-self.wait_ns)//1000)
