"""One local Start panel per desktop login. No command execution over the socket."""
import os
from pathlib import Path
import socket

from layout import PANEL_HEIGHT
from appearance import SCALES


def endpoint():
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    info = runtime.stat()
    if not runtime.is_absolute() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("A private desktop runtime directory is required")
    return str(runtime / "meshtor-start.sock")


def toggle(*, logout=False):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(0.3)
        client.sendto(b"logout" if logout else b"toggle", endpoint())


def listen(glib, switch, logout=None):
    address = endpoint()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server.setblocking(False)
    # Only the desktop supervisor starts this process. Its predecessor may
    # have exited before removing the socket.
    Path(address).unlink(missing_ok=True)
    server.bind(address)
    os.chmod(address, 0o600)

    def receive(*_):
        try:
            action = server.recv(16)
            if action == b"toggle":
                switch()
            elif action == b"logout" and logout is not None:
                logout()
        except BlockingIOError:
            pass
        return True

    glib.io_add_watch(server.fileno(), glib.PRIORITY_DEFAULT, glib.IO_IN, receive)
    return server


def scale_for(width, height, choice=0):
    # Use logical desktop space. A tall screen needs room for a narrow rail.
    if choice:
        # A large setting saved on another monitor must still leave
        # enough room to reach Settings and undo it.
        limit = min(choice, width * 100 // 540, height * 100 // 400)
        return max((s for s in SCALES[1:] if s <= limit), default=100)
    short = min(width, height)
    for minimum, factor in ((3000, 300), (2000, 200), (1450, 150), (1250, 125)):
        if short >= minimum:
            return factor
    return 100


def bar_height(scale):
    return round(PANEL_HEIGHT * scale / 100)


def geometry(width, height, *, top=False, scale=None, compact=False, panel=None):
    percent = scale or scale_for(width, height)
    gap = 8
    bar = panel if panel is not None else bar_height(percent)
    w = min(round((824 if compact else 1016) * percent / 100), max(1, width - gap * 2))
    h = min(round((568 if compact else 738) * percent / 100), max(1, height - bar - gap * 2))
    return gap, bar + gap if top else max(0, height - bar - gap - h), w, h


class DoubleTap:
    """Require press, release and a second press in the same Super hold."""
    def __init__(self):
        self.first = None
        self.down = False

    def release_super(self):
        self.first = None

    def event(self, pressed, timestamp):
        if not pressed:
            self.down = False
            return False
        if self.down:
            return False
        self.down = True
        # X timestamps are unsigned 32-bit milliseconds.
        if self.first is not None and ((timestamp - self.first) & 0xffffffff) <= 1000:
            self.first = None
            return True
        self.first = timestamp
        return False


def bind_logout(glib, action):
    """One passive X11 shortcut and modifier changes. No polling or input log."""
    import ctypes as c
    try:
        x = c.CDLL("libX11.so.6")
        bridge = c.CDLL("libX11-xcb.so.1")
        xcb = c.CDLL("libxcb.so.1")
    except OSError:
        return None
    ptr, num, uint, word = c.c_void_p, c.c_int, c.c_uint, c.c_ulong
    ref = c.POINTER(num)
    def bind(lib, name, result, *args):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, result
        return fn
    class Key(c.Structure):
        _fields_ = [("type",num), ("serial",word), ("sent",num), ("display",ptr),
                    ("window",word), ("root",word), ("child",word), ("time",word),
                    ("coords",num*4), ("state",uint), ("keycode",uint)]
    class State(c.Structure):
        _fields_ = Key._fields_[:4] + [("time",word), ("kind",num), ("device",num),
                                       ("changed",uint), ("groups",num*4), ("mods",uint), ("base",uint)]
    class Event(c.Union):
        _fields_ = [("key",Key), ("state",State), ("pad",word*24)]

    base, error, major, minor, reason = num(), num(), num(1), num(0), num()
    open_x = bind(x, "XkbOpenDisplay", ptr, c.c_char_p, ref, ref, ref, ref, ref)
    d = open_x(None, base, error, major, minor, reason)
    if not d:
        return None
    close = bind(x, "XCloseDisplay", num, ptr)
    # XKB detectable repeat replaces fake release/press pairs with presses
    # for this connection only. Without it the shortcut must stay inactive.
    supported = num()
    repeat = bind(x, "XkbSetDetectableAutoRepeat", num, ptr, num, ref)
    select = bind(x, "XkbSelectEventDetails", num, ptr, uint, uint, word, word)
    if not repeat(d, 1, supported) or not supported.value or not select(d, 0x100, 2, 3, 3):
        close(d)
        return None

    super_mask = 1 << 6  # Mod4
    f9 = bind(x, "XKeysymToKeycode", c.c_ubyte, ptr, word)(d, 0xffc6)
    root = bind(x, "XDefaultRootWindow", word, ptr)(d)
    conn = bind(bridge, "XGetXCBConnection", ptr, ptr)(d)
    if not f9 or not conn:
        close(d)
        return None
    grab = bind(xcb, "xcb_grab_key_checked", uint, ptr, c.c_ubyte, uint, c.c_ushort,
                c.c_ubyte, c.c_ubyte, c.c_ubyte)
    check = bind(xcb, "xcb_request_check", ptr, ptr, uint)
    # Checked grabs allow another WM to own the key without crashing Home.
    for locks in (0, 2, 16, 18):  # Caps Lock and Num Lock
        failure = check(conn, grab(conn, 0, root, super_mask | locks, f9, 1, 1))
        if failure:
            bind(c.CDLL(None), "free", None, ptr)(failure)
            close(d)
            return None
    pending = bind(x, "XPending", num, ptr)
    read = bind(x, "XNextEvent", num, ptr, c.POINTER(Event))
    event, taps = Event(), DoubleTap()

    def receive(fd, condition):
        if condition & (glib.IO_HUP | glib.IO_ERR):
            return False
        while pending(d):
            read(d, event)
            key = event.key
            if key.sent:
                continue
            if key.type == base.value and event.state.kind == 2:
                if not event.state.base & super_mask:
                    taps.release_super()
            elif key.type in (2, 3) and key.keycode == f9:
                if key.type == 2 and key.state & ~(2 | 16) != super_mask:
                    taps.release_super()
                    continue
                if taps.event(key.type == 2, key.time):
                    action()
        return True
    fd = bind(x, "XConnectionNumber", num, ptr)(d)
    return glib.io_add_watch(fd, glib.PRIORITY_DEFAULT, glib.IO_IN | glib.IO_HUP | glib.IO_ERR, receive)
