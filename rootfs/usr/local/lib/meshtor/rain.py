"""Local digital rain test. Only explicitly started runs use the GPU."""
import argparse
from array import array
from ctypes import c_void_p
from math import ceil, isfinite
import os
from pathlib import Path
import time

STREAMS, GLYPHS, DROPS = 280, 24, 1200
WARMUP, SECONDS = 1, 10
TARGET = 120
RATES = (120, 200)


def noise(value):
    """Same seeds as the shader. The layout and the fades never change."""
    value = ((value ^ (value >> 16)) * 0x7feb352d) & 0xffffffff
    value = ((value ^ (value >> 15)) * 0x846ca68b) & 0xffffffff
    return ((value ^ (value >> 16)) >> 8) / 16777216


def geometry():
    """Pack four corners per quad. Mesa can process many glyphs in one batch."""
    vertices, indices = array('f'), array('H')
    green = (.015, .96, .46)
    for i in range(STREAMS * GLYPHS + DROPS):
        drop = i >= STREAMS * GLYPHS
        seed = (i if drop else i // GLYPHS) * 17
        z = -36 + 50 * noise(seed + 1)
        depth = 26 - z
        x = (noise(seed + 6) * 2.3 - 1.15) * .44523 * depth
        phase = noise(seed + 3) * 42
        if drop:
            speed = 9 + 8 * noise(seed + 2)
            offset, height, rate = 0, .13 + .52 * noise(seed + 7), 0
            ink = [c * (.02 + .12 * noise(seed + 8)) for c in green]
        else:
            speed = 2.4 + 4.1 * noise(seed + 2)
            height = .28 + .24 * noise(seed + 5)
            j = i % GLYPHS
            offset, rate = j * height * 1.23, 2 + noise(i) * 5
            tail = j / (12 + 12 * noise(seed + 4))
            q = min(1., tail / .12)
            lead = 1 - q * q * (3 - 2 * q)
            fade = max(0., 1 - tail) ** 1.45 * min(1., .93 + z / 85)
            ink = [(.76 * c * (1 - lead) + tip * lead) * fade
                   for c, tip in zip(green, (.92, 1., .95))]
        vertices.extend([x, depth, speed, phase, offset, height, rate, *ink] * 4)
        # Retain stable gl_VertexID values for the seeded glyph changes, but
        # never send fully faded tails through vertex processing or clipping.
        if ink[1] == 0:
            continue
        k = i * 4
        indices.extend((k, k+1, k+2, k+2, k+1, k+3))
    return vertices, indices


def score(intervals, seconds=SECONDS, target=TARGET):
    """Milliseconds between consecutive completed paints, including slow frames."""
    if target not in RATES:
        raise ValueError("Unsupported frame rate")
    budget = 1000 / target
    ordered = sorted(intervals)
    total = sum(ordered)
    if not ordered or ordered[0] <= 0 or not isfinite(total) or total < seconds * 1000 - .001:
        raise ValueError("Run incomplete")
    count = len(ordered)
    fps = count * 1000 / total
    p95, p99 = (ordered[ceil(q * count) - 1] for q in (.95, .99))
    late = sum(dt > budget * 1.5 for dt in ordered)
    passed = (fps >= .95 * target and p95 <= budget * 1.2 and
              late * 100 <= count and ordered[-1] < 3 * budget)
    return dict(passed=passed, fps=fps, p95=p95, p99=p99, worst=ordered[-1],
                late=late, frames=count)


def renderer_type(name):
    name = name.lower()
    if any(s in name for s in ("llvmpipe", "softpipe", "swrast", "software rasterizer", "swiftshader")):
        return "Software"
    if any(s in name for s in ("virgl", "svga3d", "virtualbox")):
        return "Virtual GPU"
    return "OpenGL"


FRAGMENT = """#version 330 core
uniform sampler2D atlas;
in vec2 uv;
flat in vec2 halfSize;
flat in float cell;
flat in vec3 ink;
out vec4 color;
void main() {
    float mask;
    if (cell < 0.) {
        // Exact overlap of the axis-aligned streak with this unit pixel.
        // Capping by the full width preserves energy below one pixel.
        vec2 coverage = clamp(min(halfSize + .5 - abs(uv), 2. * halfSize), 0., 1.);
        mask = coverage.x * coverage.y;
    } else {
        mask = texture(atlas, uv).r;
    }
    color = vec4(ink * mask, 1.);
}
"""


class Scene:
    """A mipmapped font atlas and one indexed draw per frame."""
    def __init__(self, gl):
        import cairo
        from OpenGL.GL import shaders

        self.gl = gl
        self.fence = None
        self.prepared = None
        self.double_buffer = bool(gl.glGetBooleanv(gl.GL_DOUBLEBUFFER))
        self.kind = renderer_type(gl.glGetString(gl.GL_RENDERER).decode("ascii", "replace"))
        vertex = Path(__file__).with_suffix(".vert").read_text()
        self.program = shaders.compileProgram(
            shaders.compileShader(vertex, gl.GL_VERTEX_SHADER),
            shaders.compileShader(FRAGMENT, gl.GL_FRAGMENT_SHADER))
        self.size = gl.glGetUniformLocation(self.program, "size")
        self.seconds = gl.glGetUniformLocation(self.program, "seconds")
        self.vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(self.vao)
        vertices, indices = geometry()
        self.count = len(indices)
        for target, data in ((gl.GL_ARRAY_BUFFER, vertices), (gl.GL_ELEMENT_ARRAY_BUFFER, indices)):
            gl.glBindBuffer(target, gl.glGenBuffers(1))
            gl.glBufferData(target, len(data) * data.itemsize, data.tobytes(), gl.GL_STATIC_DRAW)
        for loc, length, offset in ((0, 4, 0), (1, 3, 4), (2, 3, 7)):
            gl.glEnableVertexAttribArray(loc)
            gl.glVertexAttribPointer(loc, length, gl.GL_FLOAT, False, 40, c_void_p(offset * 4))
        self.tex = gl.glGenTextures(1)
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789{}[]<>/+=:;?!$#%&*@_|~^.-()0"
        # One grayscale sheet keeps all glyphs on the same 2D sampling path.
        atlas = cairo.ImageSurface(cairo.FORMAT_A8, 1024, 256)
        pen = cairo.Context(atlas)
        options = cairo.FontOptions()
        options.set_antialias(cairo.ANTIALIAS_GRAY)
        pen.set_font_options(options)
        pen.select_font_face("DejaVu Sans Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        pen.set_font_size(46)
        for i, character in enumerate(letters[:64]):
            pen.move_to(i % 16 * 64 + 18, i // 16 * 64 + 48)
            pen.show_text(character)
        atlas.flush()
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.tex)
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_R8, 1024, 256, 0,
                        gl.GL_RED, gl.GL_UNSIGNED_BYTE, bytes(atlas.get_data()))
        # Stop at four texels per glyph edge. The coarsest mip levels of a
        # full chain blend neighboring cells together.
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAX_LEVEL, 4)
        gl.glGenerateMipmap(gl.GL_TEXTURE_2D)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)

    def prepare(self, width, height):
        """Acquire and clear only the back buffer. Never advance the animation."""
        gl = self.gl
        gl.glViewport(0, 0, width, height)
        gl.glClearColor(.002, .01, .008, 1)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        self.prepared = (width, height)

    def draw(self, width, height, elapsed):
        gl = self.gl
        # Allow one frame in flight. Never report a fast stream of GTK
        # callbacks while the GPU is falling farther and farther behind.
        if self.fence is not None:
            done = gl.glClientWaitSync(self.fence, gl.GL_SYNC_FLUSH_COMMANDS_BIT, 1_000_000_000)
            gl.glDeleteSync(self.fence)
            self.fence = None
            if done not in (gl.GL_ALREADY_SIGNALED, gl.GL_CONDITION_SATISFIED):
                raise RuntimeError("GPU timeout")
        if self.prepared != (width, height):
            self.prepare(width, height)
        self.prepared = None
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.tex)
        gl.glUniform2f(self.size, width, height)
        gl.glUniform1f(self.seconds, 12 + elapsed)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_ONE, gl.GL_ONE)
        gl.glDrawElements(gl.GL_TRIANGLES, self.count, gl.GL_UNSIGNED_SHORT, None)
        gl.glDisable(gl.GL_BLEND)
        self.fence = gl.glFenceSync(gl.GL_SYNC_GPU_COMMANDS_COMPLETE, 0)


class Canvas:
    """Use a double-buffered child of GTK's X11 window for direct GL swaps."""
    def __init__(self, area):
        from ctypes import CDLL, c_void_p, c_int, c_uint, c_char_p
        lib = CDLL("libSDL2-2.0.so.0")
        self.lib = lib

        def bind(name, result, *args):
            fn = getattr(lib, "SDL_" + name)
            fn.argtypes, fn.restype = args, result
            return fn

        self.present = bind("GL_SwapWindow", None, c_void_p)
        self.window = self.context = None
        self.release = bind("GL_DeleteContext", None, c_void_p)
        self.destroy = bind("DestroyWindow", None, c_void_p)
        self.quit = bind("QuitSubSystem", None, c_uint)
        self.pump = bind("PumpEvents", None)
        self.flush = bind("FlushEvents", None, c_uint, c_uint)
        widget = area.get_window()
        if not widget.ensure_native() or not hasattr(widget, "get_xid"):
            raise RuntimeError("No native X11 window")
        area.get_display().sync()
        # GTK owns the child window and all keyboard input. SDL only supplies
        # the GL context and swap. Never pass an XID to the Wayland backend.
        hint = bind("SetHint", c_int, c_char_p, c_char_p)
        hint(b"SDL_VIDEODRIVER", b"x11")
        hint(b"SDL_VIDEO_FOREIGN_WINDOW_OPENGL", b"1")
        if bind("InitSubSystem", c_int, c_uint)(0x20):  # SDL_INIT_VIDEO
            raise RuntimeError("SDL video failed")
        try:
            attribute = bind("GL_SetAttribute", c_int, c_int, c_int)
            attribute(17, 3)  # major
            attribute(18, 3)  # minor
            attribute(21, 1)  # core profile
            self.window = bind("CreateWindowFrom", c_void_p, c_void_p)(widget.get_xid())
            if self.window:
                self.context = bind("GL_CreateContext", c_void_p, c_void_p)(self.window)
            if not self.context:
                raise RuntimeError("OpenGL 3.3 unavailable")
            # Request immediate swaps for this benchmark alone. A driver may
            # still enforce vsync, which will show up in the measured rate.
            bind("GL_SetSwapInterval", c_int, c_int)(0)
        except Exception:
            self.close()
            raise

    def swap(self):
        self.present(self.window)
        self.pump()
        self.flush(0, 65535)

    def close(self):
        if self.context:
            self.release(self.context)
        if self.window:
            self.destroy(self.window)
        self.quit(0x20)


def run(once, seconds=SECONDS, target=TARGET, timings=False):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    from OpenGL import GL
    from OpenGL.arrays import ArrayDatatype

    # The live system has ctypes. Avoid probing for an optional NumPy install.
    ArrayDatatype.getRegistry().registerReturn("ctypesarrays")

    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import appearance
    palette = appearance.THEMES[appearance.read()]
    window = Gtk.Window(title="Rain")
    screen = window.get_screen()
    display = window.get_display()
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    bounds = monitor.get_workarea()
    window.set_default_size(min(1220, bounds.width - 48), min(820, bounds.height - 64))
    window.set_position(Gtk.WindowPosition.CENTER)
    window.set_icon_name("utilities-system-monitor")
    css = Gtk.CssProvider()
    css.load_from_data((appearance.gtk_css(palette) + f"""
        #heading {{ font: bold 17px '{palette.heading}'; }}
        #details {{ color: {palette.muted}; font: 12px 'DejaVu Sans Mono'; }}
        #state {{ color: {palette.accent}; font: bold 14px 'DejaVu Sans Mono'; }}
        #warning {{ color: {palette.caution}; font: bold 14px 'DejaVu Sans'; }}
        button {{ padding: 5px 15px; }}
    """).encode())
    Gtk.StyleContext.add_provider_for_screen(screen, css, 700)
    layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(layout)
    bar = Gtk.Box(spacing=16, border_width=14)
    layout.pack_start(bar, False, False, 0)
    bar.pack_start(Gtk.Label(label="Rain", name="heading"), False, False, 0)
    selector = Gtk.ComboBoxText()
    for rate in RATES:
        selector.append_text(f"{rate} FPS")
    selector.set_active(RATES.index(target))
    selector.get_accessible().set_name("Target frame rate")
    bar.pack_start(selector, False, False, 0)
    status = Gtk.Label(name="state", xalign=1)
    bar.pack_start(status, True, True, 0)
    again = Gtk.Button(label="Run again")
    bar.pack_end(again, False, False, 0)
    minute = Gtk.Button(label="Run for 60 s")
    bar.pack_end(minute, False, False, 0)
    area = Gtk.DrawingArea()
    area.set_app_paintable(True)
    area.set_double_buffered(False)
    layout.pack_start(area, True, True, 0)
    details = Gtk.Label(name="details", xalign=0, wrap=True, lines=2)
    details.set_max_width_chars(70)
    layout.pack_end(details, False, False, 14)
    details.set_margin_start(16)
    details.set_margin_end(16)

    scene = None
    tick_id = start = first = last = None
    result = 2
    pending = False
    samples = []
    extent = None
    next_update = 0
    deadline = 0
    timer = None
    run_seconds = seconds

    def close_timer():
        nonlocal timer
        if timer is not None:
            os.close(timer)
            timer = None

    def finish(code, heading, text):
        nonlocal result, tick_id, pending
        if tick_id is None:
            return
        if canvas is None:
            area.remove_tick_callback(tick_id)
        elif tick_id:
            GLib.source_remove(tick_id)
        close_timer()
        tick_id, pending, result = None, False, code
        status.set_name("state" if not code else "warning")
        status.set_text(heading)
        details.set_text(text)
        again.set_sensitive(True)
        minute.set_sensitive(True)
        selector.set_sensitive(True)
        print(heading, text, flush=True)
        if once:
            GLib.idle_add(Gtk.main_quit)

    def draw_frame():
        try:
            if not pending:
                render(area, None)
            if not pending:
                return
            if pixel_size(area) != extent:
                finish(2, "Size changed", "Run again at the new window size.")
                return
            canvas.swap()
            painted(None)
            # The private SDL back buffer can hold the next frame while the
            # clock sleeps. Submit the work now instead of starting the GPU
            # at the presentation deadline. Never queue more than one frame.
            if tick_id is not None and scene.double_buffer:
                scene.prepare(*extent)
                render(area, None)
                if pending:
                    GL.glFlush()
        except Exception as error:
            finish(2, "Could not present", type(error).__name__)

    def timer_tick(*_):
        # A single read consumes all expirations. A late draw never queues
        # a backlog of callbacks or counts skipped frames as rendered.
        try:
            os.read(timer, 8)
        except BlockingIOError:
            return True
        draw_frame()
        return timer is not None

    def native_tick():
        nonlocal tick_id, deadline
        tick_id = 0
        draw_frame()
        if tick_id is not None:
            now = time.monotonic()
            # A fixed timeline absorbs timer rounding and draw time. After
            # a stall, skip the missed slots instead of bursting to catch up.
            deadline += 1 / target
            if deadline < now - 1 / target:
                deadline = now
            delay = round(1000 * (deadline - now))
            tick_id = GLib.timeout_add(delay, native_tick) if delay > 0 else GLib.idle_add(native_tick)
        return False

    def tick(widget, clock):
        if widget.get_error():
            finish(2, "OpenGL unavailable", "Check Graphics in Settings. This test requires OpenGL 3.3.")
            return False
        widget.queue_render()
        return True

    def begin(button=None):
        nonlocal start, first, last, tick_id, extent, next_update, deadline, run_seconds
        nonlocal target, timer
        if tick_id is not None:
            return
        run_seconds = 60 if button is minute else seconds
        target = RATES[selector.get_active()]
        selector.set_sensitive(False)
        samples.clear()
        start = first = last = extent = None
        if scene is not None:
            scene.prepared = None
        next_update = 0
        deadline = time.monotonic()
        again.set_sensitive(False)
        minute.set_sensitive(False)
        status.set_name("state")
        status.set_text("Warming up…")
        details.set_text(f"{target} FPS target   ·   Keep visible for {run_seconds + WARMUP} seconds   ·   Esc closes the test")
        # Linux can wake on the exact frame period without a busy wait or
        # rounding each 8.33 ms interval to a whole number of milliseconds.
        if canvas and hasattr(os, "timerfd_create"):
            try:
                timer = os.timerfd_create(time.CLOCK_MONOTONIC, flags=os.TFD_NONBLOCK)
                os.timerfd_settime_ns(timer, initial=2_000_000, interval=round(1e9 / target))
                tick_id = GLib.io_add_watch(timer, GLib.PRIORITY_DEFAULT, GLib.IO_IN, timer_tick)
                return
            except (OSError, AttributeError, TypeError):
                close_timer()
        tick_id = GLib.timeout_add(2, native_tick) if canvas else area.add_tick_callback(tick)

    def pixel_size(widget):
        scale = widget.get_scale_factor()
        return widget.get_allocated_width() * scale, widget.get_allocated_height() * scale

    def render(widget, context):
        nonlocal scene, start, extent, pending
        try:
            if scene is None:
                scene = Scene(GL)
            size = pixel_size(widget)
            now = time.monotonic()
            if start is None:
                start, extent = now, size
            if size != extent and tick_id is not None:
                finish(2, "Size changed", "Run again at the new window size.")
                return True
            scene.draw(*size, now - start)
            pending = tick_id is not None
        except Exception as error:
            finish(2, "Could not draw rain", f"Check Graphics in Settings. {type(error).__name__}")
        return True

    def painted(clock):
        nonlocal pending, first, last, next_update
        # Count a real buffer swap or a GTK fallback paint, never a timer alone.
        if not pending:
            return
        pending = False
        now = time.monotonic()
        if now - start < WARMUP:
            return
        if first is None:
            first = now
        if last is not None:
            samples.append((now - last) * 1000)
        last = now
        duration = now - first
        mode = f"{scene.kind}   ·   {'OpenGL swap' if canvas else 'GTK paint'}   ·   {extent[0]} × {extent[1]}"
        if duration >= run_seconds:
            # Include the final in-flight frame in the measured time.
            try:
                if not canvas:
                    area.make_current()
                GL.glFinish()
            except Exception:
                finish(2, "Test interrupted", "Could not finish the last frame.")
                return
            samples[-1] += (time.monotonic() - now) * 1000
            data = score(samples, run_seconds, target)
            if timings:
                # Record chronological durations only after the last frame.
                print("Frame intervals (us)", *(round(ms * 1000) for ms in samples), flush=True)
            passed = data["passed"]
            heading = ("Pass" if passed else "Below target") + "   ·   {fps:.1f} FPS".format(**data)
            finish(0 if passed else 1, heading, mode + (
                "   ·   p95 {p95:.1f} ms   ·   p99 {p99:.1f} ms   ·   Worst {worst:.1f} ms"
                "   ·   {late} of {frames} frames over {limit:g} ms").format(limit=1500 / target, **data))
        elif now >= next_update:
            next_update = now + .5
            status.set_text(f"{len(samples) / duration:.1f} FPS   ·   {ceil(run_seconds-duration)} s left"
                            if samples else "Measuring…")
            details.set_text(mode + f"   ·   Target {target} FPS   ·   Esc closes the test.")

    def visibility(widget, event):
        if event.new_window_state & (Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN):
            finish(2, "Test interrupted", "Keep the window visible and run again.")

    window.connect("destroy", lambda *_: Gtk.main_quit())
    window.connect("key-press-event", lambda _, e: window.destroy() if e.keyval == Gdk.KEY_Escape else False)
    window.connect("window-state-event", visibility)
    again.connect("clicked", begin)
    minute.connect("clicked", begin)
    window.show_all()
    canvas = None
    try:
        canvas = Canvas(area)
    except (OSError, AttributeError, RuntimeError):
        area.destroy()
        area = Gtk.GLArea()
        area.set_required_version(3, 3)
        area.set_auto_render(False)
        layout.pack_start(area, True, True, 0)
        area.connect("render", render)
        area.show()
        area.get_frame_clock().connect("after-paint", painted)
    begin()
    if once:
        GLib.timeout_add_seconds(seconds + 15, lambda: finish(2, "Test interrupted", "The run timed out."))
    try:
        Gtk.main()
    finally:
        if timer is not None:
            GLib.source_remove(tick_id)
            close_timer()
        if canvas:
            canvas.close()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Print the result and close automatically")
    parser.add_argument("--minute", action="store_true", help="Measure a full minute under load")
    parser.add_argument("--timings", action="store_true", help="Print each measured frame interval in microseconds")
    parser.add_argument("--target", type=int, choices=RATES, default=TARGET, help="Requested FPS for this run")
    args = parser.parse_args()
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import rendering
    if rendering.software():
        os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    # Leave CPU time for input, Xorg and other apps on software displays.
    # The driver ignores this option on hardware. Honor an explicit override.
    os.environ.setdefault("LP_NUM_THREADS", str(max(1, min(4, (os.cpu_count() or 2) // 2))))
    raise SystemExit(run(args.once, 60 if args.minute else SECONDS, args.target, args.timings))
