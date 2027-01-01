"""Per-user backgrounds. Decode only on selection, sign-in or screen changes."""
from pathlib import Path
import os
import re
import stat

from durable import save_preference

BUILTINS = {"emerald": "Agent Garrett · Emerald", "eclipse": "Agent Garrett · Eclipse"}
FIT = {"fill": "Fill and crop", "fit": "Fit with borders", "stretch": "Stretch", "center": "Center"}
CUSTOM = re.compile(r"photo-[0-9a-f]{24}")
DEFAULT = ("theme", "fill")


def folder():
    return Path.home() / ".config/meshtor"


def image(key):
    if key in BUILTINS:
        return Path("/usr/local/share/meshtor/wallpapers") / (key + ".png")
    if CUSTOM.fullmatch(key):
        return folder() / "backgrounds" / (key + ".png")
    raise ValueError("Unknown background")


def current():
    try:
        with (folder() / "background").open("rb") as saved:
            key, fit = saved.read(80).decode("ascii").split()
        if fit in FIT and (key == "theme" or image(key).is_file()):
            return key, fit
    except (OSError, ValueError):
        pass
    return DEFAULT


def choices():
    result = {"theme": "Solid theme color", **BUILTINS}
    photo = folder() / "backgrounds"
    if photo.is_dir():
        for entry in sorted(photo.glob("photo-*.png")):
            if CUSTOM.fullmatch(entry.stem) and entry.is_file() and not entry.is_symlink():
                result[entry.stem] = f"My image · {entry.stem[6:12]}"
    return result


def save(key, fit):
    if fit not in FIT or (key != "theme" and not image(key).is_file()):
        raise ValueError("Invalid background")
    save_preference(folder() / "background", f"{key} {fit}".encode("ascii"))


def import_photo(path):
    """Check the same regular file we decode and retain only its pixels."""
    import hashlib
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    pix = GdkPixbuf.Pixbuf
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 24 * 1024**2:
            raise ValueError("Choose a local image up to 24 MiB.")
        source = f"/proc/self/fd/{fd}"
        fmt, w, h = pix.get_file_info(source)
        if not fmt or fmt.get_name() not in ("jpeg", "png") or not 0 < w*h <= 32000000:
            raise ValueError("Choose a PNG or JPEG up to 32 megapixels.")
        data = pix.new_from_file_at_scale(source, min(w, 3840), min(h, 3840), True)
        ok, png = data.apply_embedded_orientation().save_to_bufferv("png", ["compression"], ["3"])
        if not ok:
            raise ValueError("Could not copy this image.")
    key = "photo-" + hashlib.sha256(png).hexdigest()[:24]
    if not image(key).is_file():
        if len(choices()) >= 11:
            raise ValueError("Remove a saved image before adding more.")
        save_preference(image(key), png)
    return key


def placement(w, h, width, height, fit):
    if fit == "stretch":
        return 0, 0, width, height
    if fit != "center":
        scale = (min if fit == "fit" else max)(width / w, height / h)
        w, h = max(1, round(w * scale)), max(1, round(h * scale))
    return (width - w) // 2, (height - h) // 2, w, h


def paint(path, fit):
    """Paint a server-side root pixmap, then drop the client and decoder."""
    import ctypes as c
    x = c.CDLL("libX11.so.6")
    im = c.CDLL("libImlib2.so.1")
    ptr, xid, num = c.c_void_p, c.c_ulong, c.c_int

    def call(lib, name, result, types, *args):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = types, result
        return fn(*args)

    display = call(x, "XOpenDisplay", ptr, [c.c_char_p], None)
    if not display:
        return False
    try:
        screen = call(x, "XDefaultScreen", num, [ptr], display)
        def default(name, result=num):
            return call(x, "X" + name, result, [ptr, num], display, screen)
        root = call(x, "XDefaultRootWindow", xid, [ptr], display)
        width, height = default("DisplayWidth"), default("DisplayHeight")
        pixmap = call(x, "XCreatePixmap", xid, [ptr, xid, num, num, num],
                      display, root, width, height, default("DefaultDepth"))
        def set_context(name, kind, value):
            call(im, "imlib_context_set_" + name, None, [kind], value)
        set_context("display", ptr, display)
        set_context("visual", ptr, default("DefaultVisual", ptr))
        set_context("colormap", xid, default("DefaultColormap", xid))
        set_context("drawable", xid, pixmap)
        set_context("anti_alias", c.c_char, b"\x01")
        picture = call(im, "imlib_load_image", ptr, [c.c_char_p], os.fsencode(path))
        if not picture:
            return False
        set_context("image", ptr, picture)
        w = call(im, "imlib_image_get_width", num, [])
        h = call(im, "imlib_image_get_height", num, [])
        # The default GC foreground is black. Clear borders and alpha first.
        gc = call(x, "XCreateGC", ptr, [ptr, xid, xid, ptr], display, pixmap, 0, None)
        call(x, "XFillRectangle", num, [ptr, xid, ptr] + [num]*4, display, pixmap, gc, 0, 0, width, height)
        call(im, "imlib_render_image_on_drawable_at_size", None, [num]*4,
             *placement(w, h, width, height, fit))
        call(x, "XSetWindowBackgroundPixmap", num, [ptr, xid, xid], display, root, pixmap)
        call(x, "XClearWindow", num, [ptr, xid], display, root)
        return True
    finally:
        call(x, "XCloseDisplay", num, [ptr], display)


def select(desk):
    from gi.repository import Gtk, GLib, GdkPixbuf
    from desktop import pack, label, button, row
    from devices_ui import field
    import wallpaper
    import appearance
    dialog = Gtk.Dialog(title="Desktop background", transient_for=desk.window, modal=True)
    dialog.set_icon_from_file(desk.palette.app_icon("photo"))
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    apply = dialog.add_button("Apply", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    content = dialog.get_content_area()
    content.set_border_width(12)
    content.set_spacing(9)
    view = pack(content, Gtk.Image())
    view.set_size_request(320, 145)
    photos = field(content, "Picture", Gtk.ComboBoxText())
    sizing = field(content, "Placement", Gtk.ComboBoxText())
    for key, name in FIT.items():
        sizing.append(key, name)
    initial, fit = current()
    sizing.set_active_id(fit)
    buttons = pack(content, row())
    notice = pack(content, label("PNG or JPEG  ·  Up to 24 MiB", "fine", True))
    notice.set_max_width_chars(45)
    alive = True

    def changed(*_):
        key = photos.get_active_id()
        if not key:
            return
        sizing.set_sensitive(key != "theme")
        remove.set_sensitive(bool(CUSTOM.fullmatch(key)) and key != current()[0])
        apply.set_sensitive(True)
        if key == "theme":
            sample = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 320, 145)
            sample.fill((int(desk.palette.bg[1:], 16) << 8) | 255)
            view.set_from_pixbuf(sample)
            return
        def thumb():
            try:
                return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(image(key)), 340, 145, True)
            except (GLib.Error, OSError):
                return None
        def ready(data):
            if alive and photos.get_active_id() == key:
                view.set_from_pixbuf(data)
                apply.set_sensitive(data is not None)
        desk.later(thumb, ready)

    def refresh(selected):
        photos.remove_all()
        for key, name in choices().items():
            photos.append(key, name)
        if not photos.set_active_id(selected):
            photos.set_active_id("theme")

    def add():
        chooser = Gtk.FileChooserDialog(title="Choose a local image", transient_for=dialog,
                                        icon=dialog.get_icon(),
                                        action=Gtk.FileChooserAction.OPEN, modal=True)
        chooser.set_local_only(True)
        chooser.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add", Gtk.ResponseType.OK)
        types = Gtk.FileFilter()
        types.set_name("PNG or JPEG")
        for mime in ("image/png", "image/jpeg"):
            types.add_mime_type(mime)
        chooser.add_filter(types)
        path = chooser.get_filename() if chooser.run() == Gtk.ResponseType.OK else None
        chooser.destroy()
        if not path:
            return
        notice.set_text("Copying picture…")
        buttons.set_sensitive(False)
        apply.set_sensitive(False)
        photos.set_sensitive(False)
        def copy():
            try:
                return import_photo(path), "Saved a private copy. Choose Apply to use it."
            except ValueError as error:
                return None, str(error)
            except (OSError, GLib.Error):
                return None, "Could not open or save the image."
        def copied(result):
            if alive:
                key, message = result
                notice.set_text(message)
                photos.set_sensitive(True)
                buttons.set_sensitive(True)
                refresh(key or photos.get_active_id())
        desk.later(copy, copied)

    def delete():
        key = photos.get_active_id()
        if CUSTOM.fullmatch(key) and key != current()[0]:
            try:
                image(key).unlink()
                refresh(current()[0])
            except OSError:
                notice.set_text("Could not remove the saved copy.")
    pack(buttons, button("Add image…", add, "list-add-symbolic"), True)
    remove = pack(buttons, button("Remove copy", delete), True)
    photos.connect("changed", changed)
    refresh(initial)
    dialog.show_all()
    confirmed = dialog.run() == Gtk.ResponseType.OK
    key, fit = photos.get_active_id(), sizing.get_active_id()
    alive = False
    dialog.destroy()
    if confirmed:
        previous = current()
        def commit():
            import desktop_print
            custom = desktop_print.active()
            try:
                save(key, fit)
                if custom:
                    desktop_print.save(dict(custom, wall="keep"))
                if wallpaper.apply(desktop_print.palette(desk.theme, custom)) is not False:
                    return True
                save(*previous)
                if custom:
                    desktop_print.save(custom)
                wallpaper.apply(desktop_print.palette(desk.theme, custom))
            except (ValueError, OSError):
                pass
            return False
        def done(ok):
            if not ok:
                desk.message("Desktop background", "Could not apply this picture.")
        desk.later(commit, done)
