"""On-demand native device controls inside Home's scrollable Settings page."""
import math
import os
import re
import subprocess
import sys
import time

from gi.repository import GLib, Gtk, Pango

from desktop import BOOT, DEVICES, INSTALLED, button, column, grid, label, pack, row, style
import display_modes as modes
import feedback
import rendering
import sound


def card(box, title):
    section = pack(box, style(column(10), "hero"))
    pack(section, label(title, "block"))
    return section


def field(box, title, control):
    line = pack(box, row(12))
    pack(line, label(title, "caption"), True)
    control.get_accessible().set_name(title)
    control.set_valign(Gtk.Align.CENTER)
    return pack(line, control)


def picker(box, title, options=(), index=0):
    control = Gtk.ComboBoxText()
    cell = control.get_cells()[0]
    cell.set_property("ellipsize", Pango.EllipsizeMode.END)
    cell.set_property("max-width-chars", 40)
    for option in options:
        control.append_text(option)
    control.set_active(index)
    return field(box, title, control)


class ResolutionButton(Gtk.Button):
    """Choose a size inside Home, without a full-height X11 popup or pointer grab."""
    def __init__(self, section, compact):
        super().__init__()
        self.set_always_show_image(True)
        self.set_image_position(Gtk.PositionType.RIGHT)
        self.toggle_icon = Gtk.Image.new_from_icon_name("view-list-symbolic", Gtk.IconSize.BUTTON)
        self.set_image(self.toggle_icon)
        field(section, "Resolution", self)
        self.stack = pack(section, Gtk.Stack(homogeneous=False))
        self.controls = column(10)
        self.stack.add_named(self.controls, "controls")
        scroll = Gtk.ScrolledWindow(min_content_height=94 if compact else 188)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.stack.add_named(scroll, "choices")
        self.model = Gtk.ListStore(str)
        self.view = Gtk.TreeView(model=self.model, headers_visible=False, enable_search=False,
                                 activate_on_single_click=True)
        self.view.get_accessible().set_name("Available resolutions")
        self.view.append_column(Gtk.TreeViewColumn("Size", Gtk.CellRendererText(ypad=6, xpad=12), text=0))
        self.view.connect("row-activated", self.choose)
        self.view.cancel_choice = self.close_choices
        scroll.add(self.view)
        self.connect("clicked", self.toggle_choices)
        self.index = -1

    def toggle_choices(self, *_):
        if self.stack.get_visible_child_name() == "choices":
            self.close_choices()
        elif self.index >= 0:
            self.stack.set_visible_child_name("choices")
            self.toggle_icon.set_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
            path = Gtk.TreePath.new_from_indices([self.index])
            self.view.set_cursor(path)
            self.view.scroll_to_cell(path, None, True, .5, 0)
            self.view.grab_focus()

    def close_choices(self):
        self.stack.set_visible_child_name("controls")
        self.toggle_icon.set_from_icon_name("view-list-symbolic", Gtk.IconSize.BUTTON)
        self.grab_focus()

    def choose(self, view, path, column):
        self.close_choices()
        self.set_active(path.get_indices()[0])

    def set_sizes(self, options):
        self.stack.set_visible_child_name("controls")
        self.toggle_icon.set_from_icon_name("view-list-symbolic", Gtk.IconSize.BUTTON)
        self.index = -1
        self.model.clear()
        for option in options:
            self.model.append([option])

    def set_active(self, index):
        if index != self.index:
            self.index = index
            self.set_label(self.model[index][0])
            self.get_accessible().set_description(self.get_label())
            self.on_change()


def dimensions(mode):
    return re.match(r"\d+x\d+", mode[0])[0].replace("x", " × ")


def sizes(screen):
    # Some drivers move the current mode to the top after a trial. Keep the
    # menu stable even when a refresh or rollback changes the reported order.
    return sorted({dimensions(m) for m in screen.modes}, reverse=True,
                  key=lambda size: tuple(map(int, size.split(" × "))))


def timing(mode):
    return f"{float(mode[1]):g} Hz" if float(mode[1]) else "Default"


def mode_label(mode):
    width, height = map(int, dimensions(mode).split(" × "))
    divisor = math.gcd(width, height)
    ratio = (f"{width // divisor}:{height // divisor}" if height // divisor <= 32
             else f"{width / height:.2f}:1")
    if ratio == "8:5":
        ratio = "16:10"
    return f"{dimensions(mode)}  ·  {timing(mode)}  ·  {ratio}"


def run(job):
    try:
        return job()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class DevicePanel:
    def __init__(self, desk, page):
        self.desk = desk
        self.box = style(desk.content, "devices")
        self.revision = 0
        self.page = None
        self.tabs = {}
        tabs = [button("Settings", lambda: desk.go("Settings"), "loom-settings-symbolic")]
        feedback.hint(tabs[0], "All settings")
        for name, icon, _ in DEVICES:
            tab = button(name, lambda t=name: self.show_page(t), icon)
            self.tabs[name] = tab
            tabs.append(tab)
        icons_pending = False

        def update_icons(bar):
            nonlocal icons_pending
            icons_pending = False
            if self.box == self.desk.content:
                visible = bar.get_allocated_width() >= 530
                for tab in tabs:
                    tab.glyph.set_visible(visible)

        def fit_tabs(bar, rect):
            nonlocal icons_pending
            visible = rect.width >= 530
            if not icons_pending and tabs[0].glyph.get_visible() != visible:
                icons_pending = True
                GLib.idle_add(update_icons, bar)
        grid(self.box, 4, tabs).connect("size-allocate", fit_tabs)
        # Keep at most three sets of controls, scoped to this Settings visit.
        # Switching tabs should not tear down the widget tree or flash a blank
        # page before the next device read finishes.
        self.stack = pack(self.box, Gtk.Stack(homogeneous=False))
        self.pages = {}
        self.display_data = self.sound_data = self.graphics_data = None
        self.notice = pack(self.box, label("", "muted", True))
        self.show_page(page)

    def show_page(self, page):
        # Retain the tab bar and focus while moving between device pages.
        # A second click on the selected tab must not discard a pending mode.
        if page == self.page:
            return
        if self.page is not None:
            old = self.tabs[self.page].get_style_context()
            old.remove_class("primary")
            old.add_class("action")
            self.desk.scroll.get_vadjustment().set_value(0)
        self.page = page
        self.revision += 1
        if page not in self.pages:
            body = self.pages[page] = column(12)
            self.stack.add_named(body, page)
            body.show()
        self.body = self.pages[page]
        self.stack.set_visible_child(self.body)
        active = self.tabs[page].get_style_context()
        active.remove_class("action")
        active.add_class("primary")
        if page == "Display":
            self.load_display()
        elif page == "Graphics":
            self.notice.set_text("")
            prefs = rendering.preferences()
            if not self.desk.session_renderer or prefs != self.graphics_data:
                self.clear()
                self.graphics(prefs)
                self.graphics_data = prefs
                self.body.show_all()
        else:
            self.load_sound()

    def later(self, job, ready, *, read=None):
        revision = self.revision
        def complete(data):
            if self.box == self.desk.content and self.revision == revision:
                ready(data)
        if read is None:
            self.desk.later(lambda: run(job), complete)
            return
        # Switching tabs while a driver is slow must not fill Home's two
        # worker threads with duplicate queries. Only the newest page needs
        # the reply. Never merge writes, previews or explicit refreshes.
        pending = self.desk.device_reads
        waiting = read in pending
        pending[read] = complete
        if not waiting:
            def deliver(data):
                # A tab can disappear while glxinfo creates a context.
                # Keep its successful result even when the label is stale.
                if read == "graphics" and data:
                    self.desk.renderer_info = (time.monotonic(), data)
                pending.pop(read)(data)
            self.desk.later(lambda: run(job), deliver)

    def clear(self):
        self.revision += 1
        for child in self.body.get_children():
            child.destroy()

    def load_display(self, message="", *, refresh=False):
        self.revision += 1
        if refresh or message:
            self.display_data = None
        self.notice.set_text(message or ("" if self.display_data else "Checking connected displays…"))

        def received(screens):
            state = (screens, "nomodeset" in BOOT, self.desk.compact)
            if screens and state == self.display_data:
                return
            self.clear()
            self.display_data = state if screens else None
            self.display(screens, message)
        self.later(lambda: modes.query(current=not refresh), received,
                   read=None if refresh else "display")

    def display(self, screens, message):
        self.notice.set_text(message)
        active = [s for s in (screens or {}).values() if s.current]
        safe = "nomodeset" in BOOT
        if active:
            section = card(self.body, "Screen mode")
            output = picker(section, "Display", [s.name for s in active])
            self.current_mode = pack(section, label(""))
            resolution = ResolutionButton(section, self.desk.compact)
            refresh = picker(resolution.controls, "Refresh rate")
            actions = grid(resolution.controls, 2, [
                button("Preferred mode", lambda: select(screen().preferred)),
                button("Apply display", lambda: self.preview(screen().name, choice()), "object-select-symbolic", "primary")])
            preferred, apply = actions.get_child_at(0, 0), actions.get_child_at(1, 0)
            rates = []

            def screen():
                return active[output.get_active()]

            def choice():
                return rates[refresh.get_active()]

            def changed(*_):
                valid = 0 <= refresh.get_active() < len(rates)
                apply.set_sensitive(not safe and valid and choice() != screen().current)

            def speed():
                refresh.remove_all()
                rates[:] = sorted([m for m in screen().modes if dimensions(m) == resolution.get_label()],
                                  key=lambda m: -float(m[1]))
                for mode in rates:
                    refresh.append_text(timing(mode))
                best = min(rates, key=lambda m: abs(float(m[1]) - float(screen().current[1])))
                refresh.set_active(rates.index(screen().preferred if screen().preferred in rates else best))

            def select(mode):
                resolution.set_active(sizes(screen()).index(dimensions(mode)))
                refresh.set_active(rates.index(mode))

            def selected(*_):
                item = screen()
                self.current_mode.set_text(f"Current   {mode_label(item.current)}")
                preferred.set_sensitive(not safe and bool(item.preferred))
                resolution.set_sizes(sizes(item))
                select(item.current)

            output.connect("changed", selected)
            resolution.on_change = speed
            refresh.connect("changed", changed)
            selected()
            resolution.set_sensitive(not safe)
            refresh.set_sensitive(not safe)
            info = ("Safe graphics is active. Boot normally to change display modes." if safe else
                    f"Keep the new mode within {modes.SECONDS} seconds or the previous mode returns automatically.")
            pack(self.body, label(info, "muted", True))
        else:
            pack(self.body, label("No active screen reported a usable mode. Check the display and refresh.", "muted", True))
        actions = grid(self.body, 2, [
            button("Refresh displays", lambda: self.load_display(refresh=True), "view-refresh-symbolic"),
            button("Forget saved modes", self.reset_modes, "edit-undo-symbolic")])
        actions.get_child_at(1, 0).set_sensitive(bool(modes.saved()))
        if active and not safe and modes.virtual_only(screens):
            pack(self.body, button("Custom VM resolution…", self.custom, "list-add-symbolic"))
        from loom_ui import display_scale
        display_scale(self)
        self.body.show_all()

    def custom(self):
        dialog = Gtk.Dialog(title="Custom VM resolution", transient_for=self.desk.window, modal=True)
        dialog.set_icon_from_file(self.desk.palette.app_icon("screen"))
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Preview", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(14)
        box.set_spacing(8)
        pack(box, label("Virtual-1  ·  Width in multiples of 8", "block"))
        fields = []
        mode = self.display_data[0]["Virtual-1"].current
        w, h = map(int, dimensions(mode).split(" × "))
        for title, lo, hi, step, value in (("Width", 640, 3840, 8, w), ("Height", 480, 2160, 1, h),
                                           ("Refresh rate (Hz)", 50, 240, 1, round(float(mode[1])))):
            spin = field(box, title, Gtk.SpinButton.new_with_range(lo, hi, step))
            spin.set_snap_to_ticks(True)
            spin.set_numeric(True)
            spin.set_value(value)
            fields.append(spin)
        pack(box, label("Reverts after 15 seconds unless kept. The host display may run slower.", "muted", True))
        dialog.show_all()
        preview = dialog.run() == Gtk.ResponseType.OK
        values = [item.get_value_as_int() for item in fields]
        dialog.destroy()
        if preview:
            self.notice.set_text("Checking virtual display timing…")
            def registered(mode):
                if mode:
                    self.preview("Virtual-1", mode)
                else:
                    self.load_display("Mode unavailable. Try a smaller resolution or lower rate.", refresh=True)
            self.later(lambda: modes.register(*values), registered)

    def reset_modes(self):
        try:
            modes.save({})
            self.load_display("Automatic selection will resume at next sign-in. The current mode is unchanged.")
        except OSError:
            self.notice.set_text("Could not clear saved modes.")

    def preview(self, name, mode):
        if getattr(self.desk, "previewing", False):
            return
        try:
            guard = subprocess.Popen([sys.executable, "-I", "-B", modes.__file__, name, *mode],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True)
        except OSError:
            self.notice.set_text("Could not start the preview. The screen is unchanged.")
            return
        self.desk.previewing = True
        self.box.set_sensitive(False)
        self.notice.set_text("Applying the new display mode…")

        def finished(result):
            self.desk.previewing = False
            if self.box == self.desk.content:
                self.box.set_sensitive(True)
                self.load_display({
                    "kept": "Display saved." if INSTALLED else "Display set for this live session.",
                    "reverted": "Previous display mode restored.",
                    "unavailable": "This mode is no longer available. Check the updated list.",
                    "failed": "Could not apply or save that mode. Previous mode restored.",
                }.get(result, "Could not verify the display. Check the active mode or start in Safe graphics."),
                    refresh=True)

        def ready(line):
            keep = False
            if line == b"ready\n" and self.box == self.desk.content:
                self.current_mode.set_text(f"Preview   {mode_label(mode)}")
                self.notice.set_text("Keep this mode or revert to the previous display.")
                keep = self.confirm(name, mode)

            def finish():
                with guard:
                    if keep:
                        try:
                            guard.stdin.write(b"K")
                            guard.stdin.flush()
                        except BrokenPipeError:
                            pass
                    guard.stdin.close()
                    return (guard.stdout.readline() if line == b"ready\n" else line).decode().strip()
            self.desk.later(lambda: run(finish), finished)
        self.desk.later(guard.stdout.readline, ready)

    def confirm(self, name, mode):
        dialog = Gtk.MessageDialog(transient_for=self.desk.window, modal=True,
                                   title="Display settings", icon=self.desk.window.get_icon(),
                                   text="Keep these display settings?")
        dialog.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
        dialog.add_button("Revert", Gtk.ResponseType.CANCEL)
        style(dialog.add_button("Keep changes", Gtk.ResponseType.ACCEPT), "primary")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        end = time.monotonic() + modes.SECONDS

        def countdown():
            remaining = math.ceil(end - time.monotonic())
            dialog.format_secondary_text(f"{name}  ·  {mode_label(mode)}\n"
                                         f"Reverting in {max(0, remaining)} s.")
            if remaining <= 0:
                dialog.response(Gtk.ResponseType.CANCEL)
            return True
        countdown()
        clock = GLib.timeout_add(200, countdown)
        try:
            return dialog.run() == Gtk.ResponseType.ACCEPT
        finally:
            GLib.source_remove(clock)
            dialog.destroy()

    def graphics(self, prefs):
        section = card(self.body, "Graphics processor")
        adapter = pack(section, label("Checking OpenGL…"))
        def identify():
            result = subprocess.run(["glxinfo", "-B"], env={**os.environ, "LC_ALL": "C"},
                                    timeout=3, capture_output=True, text=True)
            if result.returncode:
                return None
            return next((line.partition(":")[2].strip() for line in result.stdout.splitlines()
                         if line.startswith("OpenGL renderer string:")), None)

        def found(name):
            adapter.set_text(name or "OpenGL renderer unavailable")
            feedback.hint(adapter, adapter.get_text())
        # glxinfo creates a GL context. Reuse a successful reading briefly
        # in this process, without exposing adapter names to child apps.
        cached = self.desk.renderer_info
        if self.desk.session_renderer:
            found(self.desk.session_renderer)
        elif cached and time.monotonic() - cached[0] < 30:
            found(cached[1])
        else:
            self.later(identify, found, read="graphics")
        hardware = field(section, "Hardware acceleration", Gtk.Switch(active=prefs.hardware))
        hardware.set_sensitive(os.getenv("MESHTOR_SOFTWARE_RENDERING") != "1")
        web = field(section, "GPU compositing in Web", Gtk.Switch(active=prefs.web))
        values = ["auto", "1", "0"]
        backing = picker(section, "Window buffering", ["Automatic", "On", "Off"], values.index(prefs.backing))
        backing.set_sensitive(os.getenv("MESHTOR_WINDOW_BACKING") not in ("1", "0"))
        status = pack(section, label("", "muted", True))
        pack(section, label("Reopen Garrett, Web and Rain to use new acceleration settings. "
                            "Window buffering changes how the desktop redraws windows while dragging.", "fine", True))

        def describe():
            enabled = hardware.get_active() and hardware.get_sensitive()
            web.set_sensitive(enabled and os.getenv("WEBKIT_DISABLE_DMABUF_RENDERER") != "1")
            if not enabled or os.getenv("MESHTOR_SOFTWARE_RENDERING") == "1":
                text = "Software rendering requested."
            elif os.getenv("MESHTOR_ACCELERATED") == "1":
                text = "Accelerated OpenGL detected."
            else:
                text = "Automatic selection. Hardware acceleration was not detected at sign-in."
            status.set_text(text + (" Web can use the GPU." if rendering.accelerated() else " Web uses software."))

        def save(*_):
            try:
                rendering.save(rendering.Preferences(hardware.get_active(), web.get_active(),
                                                     values[backing.get_active()]))
            except OSError:
                self.desk.message("Graphics", "Could not save your graphics settings.")
                self.desk.go("Settings", device="Graphics")
                return
            describe()
            self.notice.set_text("Saved." if INSTALLED else "Saved for this live session.")
        hardware.connect("notify::active", save)
        web.connect("notify::active", save)
        backing.connect("changed", save)
        describe()
        pack(self.body, label("RAIN BENCHMARK", "key"))
        counts = ["auto", *map(str, range(1, min(os.cpu_count() or 1, 8) + 1))]
        current = rendering.rain_threads()
        threads = picker(self.body, "Rain software threads", ["Automatic", *counts[1:]],
                         counts.index(current) if current in counts else 0)
        def thread_count(control):
            try:
                rendering.save_threads(counts[control.get_active()])
                self.notice.set_text("Applies on the next software run. GPU rendering is unaffected.")
            except OSError:
                self.notice.set_text("Could not save the thread count.")
        threads.connect("changed", thread_count)
        grid(self.body, 2, [button(f"Run at {fps} FPS", lambda hz=fps: self.desk.run("rain", "--target", hz),
                                   "media-playback-start-symbolic") for fps in ("120", "200")])
        pack(self.body, label("The benchmark target leaves the display refresh rate unchanged.", "fine", True))
        pack(self.body, button("Meridian 3D benchmark", lambda: self.desk.run("rain", "--meridian"),
                               "loom-meridian-symbolic"))
        pack(self.body, button("Graphics report", lambda: self.desk.term("mesh-graphics"), "loom-screen-symbolic"))

    def load_sound(self, message="", *, refresh=False):
        self.revision += 1
        if refresh:
            self.sound_data = None
        cached = self.sound_data
        if not cached:
            self.clear()
        self.notice.set_text(message or ("" if cached else "Checking sound devices…"))

        def received(groups):
            # A slider may have started a write during this read.
            if cached is not self.sound_data or (groups and groups == cached):
                return
            self.clear()
            self.sound_data = groups
            self.audio(groups, message)
        self.later(sound.read, received, read=None if refresh else "sound")

    def audio(self, groups, message):
        self.notice.set_text(message)
        if groups is None:
            pack(self.body, label("Could not reach the sound service. Refresh to try again.", "muted", True))
        else:
            for kind, title in ((sound.OUTPUT, "Output"), (sound.INPUT, "Input")):
                group, level = groups[kind]
                if group and level is not None:
                    SoundControl(self, title, group, level)
                elif group:
                    pack(self.body, label(f"{title} level unavailable. Check the advanced mixer.", "muted", True))
                else:
                    pack(self.body, label("No output device. Connect speakers or enable audio in the VM launcher."
                                          if kind == sound.OUTPUT else "No microphone detected.", "muted", True))
        grid(self.body, 2, [button("Refresh devices", lambda: self.load_sound(refresh=True), "view-refresh-symbolic"),
                            button("Advanced mixer", lambda: self.desk.run("pavucontrol"), "audio-card-symbolic")])
        self.body.show_all()


class SoundControl:
    """Serialize writes and coalesce repeated slider updates while PipeWire is busy."""
    def __init__(self, panel, title, group, level):
        self.panel = panel
        self.group = group
        self.pending = {}
        self.busy = False
        self.updating = False
        self.test = None
        self.section = card(panel.body, title)
        names = [d.title for d in group]
        options = [d.title if names.count(d.title) == 1 else f"{d.id}  ·  {d.title}" for d in group]
        self.picker = picker(self.section, "Default device", options)
        self.picker.get_accessible().set_name(f"Default {title.lower()} device")
        feedback.hint(self.picker, group[0].title)
        line = pack(self.section, row(12))
        pack(line, label("Volume", "caption"))
        self.slider = pack(line, Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1), True)
        self.slider.set_draw_value(False)
        self.slider.set_valign(Gtk.Align.CENTER)
        self.slider.get_accessible().set_name(title + " volume")
        self.value = pack(line, label("", "block"))
        self.value.set_width_chars(5)
        self.mute = field(self.section, "Mute output" if title == "Output" else "Mute microphone", Gtk.Switch())
        if title == "Output":
            self.test = pack(self.section, button("Test sound", lambda: self.send("test"), "audio-volume-high-symbolic"))
        self.update(level)
        self.picker.connect("changed", lambda _: self.send("default"))
        self.slider.connect("value-changed", self.volume)
        self.mute.connect("notify::active", lambda *_: self.send("mute", self.mute.get_active()))

    def update(self, level):
        volume, muted = level
        self.updating = True
        self.slider.set_value(volume)
        self.value.set_text(f"{volume}%")
        self.mute.set_active(muted)
        self.picker.set_sensitive(True)
        if self.test:
            self.test.set_sensitive(not muted and volume > 0)
        self.updating = False

    def volume(self, slider):
        volume = round(slider.get_value())
        self.value.set_text(f"{volume}%")
        self.send("volume", volume)

    def send(self, action, value=None):
        if self.updating:
            return
        self.panel.sound_data = None
        self.pending[action] = value
        if self.busy:
            return
        self.apply()

    def apply(self):
        self.busy = True
        action = next(iter(self.pending))
        value = self.pending.pop(action)
        device = self.group[self.picker.get_active()]
        self.picker.set_sensitive(False)
        if self.test:
            self.test.set_sensitive(False)
        if action == "default":
            self.section.set_sensitive(False)
        self.panel.notice.set_text("Playing test sound…" if action == "test" else "")

        def done(level):
            if level is None:
                self.panel.load_sound("Could not update this device. Check its connection and mixer settings.", refresh=True)
            elif action == "default":
                self.panel.load_sound(refresh=True)
            elif self.pending:
                self.apply()
            else:
                self.update(level)
                self.busy = False
                if action == "test":
                    self.panel.notice.set_text("Test finished. If you heard nothing, check the output and mixer.")
        self.panel.later(lambda: sound.change(device, action, value), done)
