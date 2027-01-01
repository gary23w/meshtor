"""Probe an unmapped X11 OpenGL window in a disposable process via the EGL path used by QEMU GTK."""
import ctypes as c
import sys


def function(library, name, result, *arguments):
    f = getattr(library, name)
    f.restype = result
    f.argtypes = arguments
    return f


def check():
    pointer, integer, uint, xid = c.c_void_p, c.c_int, c.c_uint, c.c_ulong
    x = c.CDLL("libX11.so.6")
    display = function(x, "XOpenDisplay", pointer, c.c_char_p)(None)
    if not display:
        raise RuntimeError("X11 display unavailable")
    query = function(x, "XQueryExtension", integer, pointer, c.c_char_p, pointer, pointer, pointer)
    if query(display, b"DRI3", c.byref(integer()), c.byref(integer()), c.byref(integer())):
        return b""  # Keep the native DRI3 path when the server advertises it.
    egl = c.CDLL("libEGL.so.1")
    gl = c.CDLL("libGL.so.1")
    d = function(egl, "eglGetDisplay", pointer, pointer)(display)

    def require(value, step):
        if not value:
            code = function(egl, "eglGetError", integer)()
            raise RuntimeError(f"{step} failed ({code:#x})")
        return value

    require(function(egl, "eglInitialize", uint, pointer, pointer, pointer)(d, None, None), "eglInitialize")
    require(function(egl, "eglBindAPI", uint, uint)(0x30A2), "eglBindAPI")  # EGL_OPENGL_API
    root = function(x, "XDefaultRootWindow", xid, pointer)(display)
    screen = function(x, "XDefaultScreen", integer, pointer)(display)
    visual = function(x, "XDefaultVisual", pointer, pointer, integer)(display, screen)
    native = function(x, "XVisualIDFromVisual", xid, pointer)(visual)
    attrs = (integer * 7)(0x3033, 4, 0x3040, 8, 0x302E, native, 0x3038)  # WINDOW, OPENGL, NATIVE_VISUAL_ID
    choose = function(egl, "eglChooseConfig", uint, pointer, pointer, pointer, integer, pointer)
    config, count = pointer(), integer()
    require(choose(d, attrs, c.byref(config), 1, c.byref(count)) and count.value, "eglChooseConfig")
    window = function(x, "XCreateSimpleWindow", xid, pointer, xid, integer, integer, uint, uint, uint, xid, xid)
    w = require(window(display, root, 0, 0, 4, 4, 0, 0, 0), "XCreateSimpleWindow")
    surface = function(egl, "eglCreateWindowSurface", pointer, pointer, pointer, xid, pointer)
    s = require(surface(d, config, w, None), "eglCreateWindowSurface")
    create = function(egl, "eglCreateContext", pointer, pointer, pointer, pointer, pointer)
    profile = (integer * 7)(0x3098, 3, 0x30fb, 3, 0x30fd, 1, 0x3038)  # OpenGL 3.3 core
    context = require(create(d, config, None, profile), "eglCreateContext")
    activate = function(egl, "eglMakeCurrent", uint, pointer, pointer, pointer, pointer)
    require(activate(d, s, s, context), "eglMakeCurrent")
    get_string = function(gl, "glGetString", c.c_char_p, uint)
    name = get_string(0x1F01)  # GL_RENDERER
    function(gl, "glClearColor", None, *([c.c_float]*4))(0, 1, 0, 1)
    function(gl, "glClear", None, uint)(0x4000)
    rgba = (c.c_ubyte * 4)()
    read = function(gl, "glReadPixels", None, integer, integer, integer, integer, uint, uint, pointer)
    read(0, 0, 1, 1, 0x1908, 0x1401, rgba)
    require(not function(gl, "glGetError", uint)() and bytes(rgba[:3]) == b"\x00\xff\x00", "GL readback")
    require(function(egl, "eglSwapBuffers", uint, pointer, pointer)(d, s), "eglSwapBuffers")
    activate(d, None, None, None)
    function(egl, "eglDestroyContext", uint, pointer, pointer)(d, context)
    function(egl, "eglDestroySurface", uint, pointer, pointer)(d, s)
    function(egl, "eglTerminate", uint, pointer)(d)
    function(x, "XDestroyWindow", integer, pointer, xid)(display, w)
    function(x, "XCloseDisplay", integer, pointer)(display)
    return name or b""


if __name__ == "__main__":
    try:
        print(check().decode("utf8", "replace"))
    except (OSError, RuntimeError, AttributeError) as error:
        sys.exit(str(error))
