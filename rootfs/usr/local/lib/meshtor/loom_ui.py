"""Local Loom editor. Only Apply changes the session or a saved preference."""
from gi.repository import Gdk, Gtk, Pango

import appearance
import desktop_print
from desktop import button, column, grid, label, pack, row, style


def picker(title, choices, selected):
    field = Gtk.ComboBoxText()
    field.get_accessible().set_name(title)
    for key, caption in choices:
        field.append(str(key), caption)
    field.set_active_id(str(selected))
    cell = field.get_cells()[0]
    cell.set_property("ellipsize", Pango.EllipsizeMode.END)
    cell.set_property("max-width-chars", 16)
    return field


def scale_picker(current):
    return picker("Interface scale", [(n, f"{n}%" if n else "Automatic") for n in appearance.SCALES], current)


def display_scale(panel):
    desk = panel.desk
    line = pack(panel.body, row())
    pack(line, label("Interface scale", "block"), True)
    field = pack(line, scale_picker(appearance.personal().scale))

    def resize():
        settings = appearance.personal()._replace(scale=int(field.get_active_id()))
        try:
            appearance.save_personal(settings)
        except (OSError, ValueError):
            panel.notice.set_text("Could not save the scale.")
            return
        desk.personal = settings
        desk.resolution(desk.window.get_screen(), paint=False)
        panel.notice.set_text("Scale saved. Reopen other apps to pick up their theme.")
    pack(line, button("Set size", resize))
    pack(panel.body, label("Scales Start, the panel and window titles. Automatic follows screen size. "
                           "Use Loom for type and spacing.", "fine", True))


def editor(desk):
    body = desk.content
    initial = desk.personal
    papers = appearance.papers()
    head = pack(body, row())
    pack(head, button("Settings", lambda: desk.go("Settings"), "go-previous-symbolic"))
    pack(head, label("Customize Loom", "heading"), True)
    preview = pack(body, style(column(5), "proof"))
    preview.set_border_width(desk.unit(9))
    preview_css = Gtk.CssProvider()
    preview.get_style_context().add_provider(preview_css, 800)
    example = pack(preview, label("", "proof-title"))
    sample = pack(preview, label("", "proof-copy"))
    for node in (example, sample):
        node.get_style_context().add_provider(preview_css, 800)

    swatches = {}
    selected = [initial.paper]
    def choose(name):
        selected[0] = name
        for key in ("accent", "text"):
            fields[key].set_text(getattr(papers[name], key))
        update()

    for name, p in papers.items():
        choice = style(Gtk.Button(), "swatch")
        tile = column(3)
        choice.add(tile)
        inks = pack(tile, Gtk.DrawingArea())
        inks.set_size_request(-1, desk.unit(17))
        def draw(area, cr, paper=p):
            width = area.get_allocated_width()
            colors = (paper.panel, paper.text, paper.secondary, paper.accent)
            for i, ink in enumerate(colors):
                color = Gdk.RGBA()
                color.parse(ink)
                Gdk.cairo_set_source_rgba(cr, color)
                cr.rectangle(i * width / 4, 0, width / 4 + 1, area.get_allocated_height())
                cr.fill()
        inks.connect("draw", draw)
        choice.title = pack(tile, label(name, "caption"))
        choice.get_accessible().set_name(name + " palette")
        choice.connect("clicked", lambda _, n=name: choose(n))
        swatches[name] = choice
    grid(body, 2 if desk.tiny else 3 if desk.slim or desk.prefs[0] else 4, swatches.values())

    def group(caption, field):
        box = column(4)
        pack(box, label(caption, "fine"))
        pack(box, field)
        return box

    fields = {}
    controls = []
    for key, title in (("accent", "Accent"), ("text", "Text")):
        line = row(6)
        entry = fields[key] = pack(line, Gtk.Entry(), True)
        entry.set_width_chars(7)
        entry.set_max_length(7)
        entry.get_accessible().set_name(title + " hex color")
        entry.set_text(getattr(initial, key) or getattr(papers[initial.paper], key))
        def pick(e=entry, name=title):
            dialog = Gtk.ColorChooserDialog(title=name, transient_for=desk.window, modal=True)
            dialog.set_use_alpha(False)
            color = Gdk.RGBA()
            if color.parse(e.get_text()):
                dialog.set_rgba(color)
            if dialog.run() == Gtk.ResponseType.OK:
                c = dialog.get_rgba()
                e.set_text("#" + "".join(f"{round(v * 255):02x}" for v in (c.red, c.green, c.blue)))
            dialog.destroy()
        pick_button = pack(line, button("", pick, "color-select-symbolic"))
        pick_button.get_accessible().set_name("Pick " + title.lower() + " color")
        controls.append(group(title, line))
    face = picker("Typeface", [(s, s) for s in appearance.FONTS], initial.face)
    size = picker("Text size", [(n, f"{n} px") for n in range(12, 21)], initial.pixels)
    scale = scale_picker(initial.scale)
    density = picker("Spacing", [(0, "Comfortable"), (1, "Compact")], int(initial.compact))
    controls.extend(group(title, field) for title, field in (("Typeface", face), ("Text size", size),
                                                            ("Interface scale", scale), ("Spacing", density)))
    grid(body, 1 if desk.tiny else 2 if desk.slim or desk.prefs[0] else 3, controls)
    notice = pack(body, label("", "fine", True))
    def settings():
        base = papers[selected[0]]
        def override(key):
            value = fields[key].get_text().lower()
            return "" if value == getattr(base, key) else value
        return appearance.Personal(selected[0], face.get_active_id(), int(size.get_active_id()),
                                   override("accent"), override("text"), int(scale.get_active_id()),
                                   density.get_active_id() == "1")

    def update(*_):
        for name, swatch in swatches.items():
            swatch.title.set_text(("✓ " if name == selected[0] else "") + name)
            swatch.get_accessible().set_description("Selected" if name == selected[0] else "Use palette")
        try:
            value = settings()
            for field in fields.values():
                if not field.get_text():
                    raise ValueError("Enter a hex color or select a palette.")
            p = appearance.loom(value)
        except ValueError as error:
            notice.set_text(str(error))
            save.set_sensitive(False)
            return
        save.set_sensitive(True)
        example.set_text(f"{value.paper}   /   {value.face}   {value.pixels} px")
        sample.set_text("Files, messages and settings   0123456789")
        preview.set_spacing(desk.unit(2 if value.compact else 6))
        preview_css.load_from_data(f"""
          .proof {{background:{p.panel};padding:10px 14px;border-left:4px solid {p.accent};}}
          .proof-title {{font:bold {desk.unit(p.pixels+4)}px '{p.face}';color:{p.accent};}}
          .proof-copy {{font:{desk.unit(p.pixels)}px '{p.face}';color:{p.text};}}
        """.encode())
        notice.set_text("Apply switches to Loom. App prints keep their own colors. Reopen apps for new type." if
                        not desk.prefs[1] else "High contrast is on. Turn it off in Settings to see your palette.")

    def reset():
        default = appearance.Personal()
        for field, value in ((size, default.pixels), (face, default.face), (scale, 0), (density, 0)):
            field.set_active_id(str(value))
        choose(default.paper)

    def apply():
        try:
            value = settings()
            appearance.save_personal(value)
            if desktop_print.read():
                desktop_print.save(None)
            appearance.write(appearance.DEFAULT)
        except (ValueError, OSError) as error:
            desk.message("Appearance", str(error))
            return
        desk.personal = value
        desk.theme = appearance.DEFAULT
        desk.custom = desktop_print.active()
        desk.resolution(desk.window.get_screen(), paint=False)
        desk.go("Home")

    line = pack(body, row())
    pack(line, button("Reset preview", reset, "edit-undo-symbolic"), True)
    save = pack(line, button("Apply Loom", apply, "object-select-symbolic", "primary"), True)
    for field in (face, size, scale, density, *fields.values()):
        field.connect("changed", update)
    update()
