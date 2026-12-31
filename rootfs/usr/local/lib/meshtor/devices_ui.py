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


def dimensions(mode):
    return re.match(r"\d+x\d+", mode[0])[0].replace("x", " × ")


def timing(mode):
    return f"{float(mode[1]):g} Hz" if float(mode[1]) else "Default"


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
        tabs = [button("Back", lambda: desk.go("Settings"), "go-previous-symbolic")]
        tabs[0].set_tooltip_text("All settings")
        for name, icon, _ in DEVICES:
            tabs.append(button(name, lambda t=name: desk.go("Settings", device=t), icon,
                               "primary" if page == name else "action"))
        def fit_tabs(bar, rect):
            visible = rect.width >= 530
            for tab in tabs:
                if tab.glyph.get_visible() != visible:
                    GLib.idle_add(tab.glyph.set_visible, visible)
        grid(self.box, 4, tabs).connect("size-allocate", fit_tabs)
        self.body = pack(self.box, column(12))
        self.notice = pack(self.box, label("", "muted", True))
        if page == "Display":
            self.load_display()
        elif page == "Graphics":
            self.graphics()
        else:
            self.load_sound()

    def later(self, job, ready):
        revision = self.revision
        def complete(data):
            if self.box == self.desk.content and self.revision == revision:
                ready(data)
        self.desk.later(lambda: run(job), complete)

    def clear(self):
        self.revision += 1
        for child in self.body.get_children():
            child.destroy()

    def load_display(self, message=""):
        self.clear()
        self.notice.set_text(message or "Checking connected displays…")
        self.later(modes.query, lambda screens: self.display(screens, message))

    def display(self, screens, message):
        self.notice.set_text(message)
        active = [s for s in (screens or {}).values() if s.current]
        safe = "nomodeset" in BOOT
        if active:
            section = card(self.body, "Screen mode")
            output = picker(section, "Display", [s.name for s in active])
            current = pack(section, label(""))
            resolution = picker(section, "Resolution")
            refresh = picker(section, "Refresh rate")
            actions = grid(section, 2, [
                button("Preferred mode", lambda: select(screen().preferred)),
                button("Apply display", lambda: self.preview(screen().name, choice()), "object-select-symbolic", "primary")])
            preferred, apply = actions.get_child_at(0, 0), actions.get_child_at(1, 0)
            rates = []

            def screen():
                return active[output.get_active()]

            def choice():
                return rates[refresh.get_active()]

            def changed(*_):
                if refresh.get_active() >= 0:
                    apply.set_sensitive(not safe and choice() != screen().current)

            def speed(*_):
                if resolution.get_active() < 0:
                    return
                rates[:] = sorted([m for m in screen().modes if dimensions(m) == resolution.get_active_text()],
                                  key=lambda m: -float(m[1]))
                refresh.remove_all()
                for mode in rates:
                    refresh.append_text(timing(mode))
                best = min(rates, key=lambda m: abs(float(m[1]) - float(screen().current[1])))
                refresh.set_active(rates.index(screen().preferred if screen().preferred in rates else best))

            def select(mode):
                sizes = list(dict.fromkeys(dimensions(m) for m in screen().modes))
                resolution.set_active(sizes.index(dimensions(mode)))
                refresh.set_active(rates.index(mode))

            def selected(*_):
                item = screen()
                current.set_text(f"Current   {dimensions(item.current)}  ·  {timing(item.current)}")
                preferred.set_sensitive(not safe and bool(item.preferred))
                resolution.remove_all()
                for name in dict.fromkeys(dimensions(m) for m in item.modes):
                    resolution.append_text(name)
                select(item.current)

            output.connect("changed", selected)
            resolution.connect("changed", speed)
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
            button("Refresh displays", self.load_display, "view-refresh-symbolic"),
            button("Forget saved modes", self.reset_modes, "edit-undo-symbolic")])
        actions.get_child_at(1, 0).set_sensitive(bool(modes.saved()))
        self.body.show_all()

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
                }.get(result, "Could not verify the display. Check the active mode or start in Safe graphics."))

        def ready(line):
            keep = (line == b"ready\n" and self.box == self.desk.content and
                    self.confirm(name, mode))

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
                                   text="Keep these display settings?")
        dialog.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
        dialog.add_button("Revert", Gtk.ResponseType.CANCEL)
        style(dialog.add_button("Keep changes", Gtk.ResponseType.ACCEPT), "primary")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        end = time.monotonic() + modes.SECONDS

        def countdown():
            remaining = math.ceil(end - time.monotonic())
            dialog.format_secondary_text(f"{name}  ·  {dimensions(mode)}  ·  {timing(mode)}\n"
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

    def graphics(self):
        section = card(self.body, "Graphics processor")
        adapter = pack(section, label("Checking OpenGL…"))
        def identify():
            result = subprocess.run(["glxinfo", "-B"], env={**os.environ, "LC_ALL": "C"},
                                    timeout=3, capture_output=True, text=True)
            return next((line.partition(":")[2].strip() for line in result.stdout.splitlines()
                         if line.startswith("OpenGL renderer string:")), None)

        def found(name):
            adapter.set_text(name or "OpenGL renderer unavailable")
            adapter.set_tooltip_text(name)
        self.later(identify, found)
        prefs = rendering.preferences()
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
        grid(self.body, 2, [button(f"Run at {fps} FPS", lambda hz=fps: self.desk.run("rain", "--target", hz),
                                   "media-playback-start-symbolic") for fps in ("120", "200")])
        pack(self.body, label("The benchmark target leaves the display refresh rate unchanged.", "fine", True))
        pack(self.body, button("Full graphics report", lambda: self.desk.term("mesh-graphics"), "utilities-terminal-symbolic"))

    def load_sound(self, message=""):
        self.clear()
        self.notice.set_text(message or "Checking sound devices…")
        self.later(sound.read, lambda groups: self.audio(groups, message))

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
        grid(self.body, 2, [button("Refresh devices", self.load_sound, "view-refresh-symbolic"),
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
        self.picker.set_tooltip_text(group[0].title)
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
                self.panel.load_sound("Could not update this device. Check its connection and mixer settings.")
            elif action == "default":
                self.panel.load_sound()
            elif self.pending:
                self.apply()
            else:
                self.update(level)
                self.busy = False
                if action == "test":
                    self.panel.notice.set_text("Test finished. If you heard nothing, check the output and mixer.")
        self.panel.later(lambda: sound.change(device, action, value), done)
