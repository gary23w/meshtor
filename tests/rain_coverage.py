"""Check the real shader's subpixel coverage on an isolated GL display."""
from array import array
from ctypes import c_ubyte
import math
import sys


def measure():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkX11", "3.0")
    from gi.repository import Gtk, GdkX11
    from OpenGL import GL
    from OpenGL.arrays import ArrayDatatype
    import rain

    ArrayDatatype.getRegistry().registerReturn("ctypesarrays")
    window = Gtk.Window()
    window.set_default_size(128, 128)
    area = Gtk.DrawingArea()
    window.add(area)
    window.show_all()
    if not isinstance(area.get_window(), GdkX11.X11Window):
        raise RuntimeError("An isolated X11 display is required")
    canvas = rain.Canvas(area)
    try:
        scene = rain.Scene(GL)
        # Put a single 0.8 px wide drop on the center row. Reuse the production
        # vertex buffer, projection, fragment shader, blend state and fence.
        scene.count = 6
        depth = 26.0
        y = -depth / 31
        phase = 23 - y
        scale = 64 / (.44523 * (31 * depth - y) / 31.016)
        baseline = (24 - phase - 15) * .035 + .25 * math.sin(phase)
        brightness = []
        for step in range(17):
            x = (step / 16) / scale - baseline
            quad = array("f", [x, depth, 0, phase, 0, 8 / scale, 0, 1, 1, 0] * 4)
            GL.glBufferSubData(GL.GL_ARRAY_BUFFER, 0, len(quad) * 4, quad.tobytes())
            # Cancel the scene's initial 12 second offset to keep wind at 0.
            scene.draw(128, 128, -12)
            data = (c_ubyte * 32)()
            GL.glReadPixels(60, 64, 8, 1, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, data)
            row = list(data[::4])
            brightness.append(round(sum(v - row[0] for v in row) / 255, 4))
        print("Integrated brightness across one pixel", *brightness, flush=True)
        if max(abs(x - .8) for x in brightness) > .015:
            raise AssertionError("Streak brightness changed with subpixel position")
    finally:
        canvas.close()
        window.destroy()


if __name__ == "__main__":
    if sys.argv[1:] != ["--disposable"]:
        raise SystemExit("Use --disposable on an isolated test display")
    measure()
