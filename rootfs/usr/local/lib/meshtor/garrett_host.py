"""Launch Garrett as the logged-in user, on explicit request."""
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
from garrett_account import PORT
from garrett_update import BUNDLED, program
from layout import PANEL_HEIGHT
import rendering
import appearance
import desktop_print

PROGRAM = program()
DESK = Path("/opt/meshtor-desk/bin/agent-garrett")


def require_mesh_lock():
    """The system firewall, not the proxy environment, is the egress boundary."""
    if os.geteuid() in (0, 731, 732):
        raise PermissionError("Open Agent Garrett as your MeshTor desktop user.")
    try:
        for path in ("/etc/meshtor-version", "/usr/local/lib/meshtor/firewall",
                     "/etc/systemd/system/nftables.service.d/lock.conf",
                     "/etc/nftables.conf", "/etc/nftables-offline.conf"):
            st = Path(path).lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
                raise ValueError
        subprocess.run(["/usr/bin/systemctl", "--system", "is-active", "--quiet", "nftables.service"],
                       check=True, timeout=3, env={"PATH": "/usr/bin:/bin"},
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (ValueError, OSError, subprocess.SubprocessError):
        raise PermissionError("Garrett needs the active MeshTor firewall. No connection was opened.") from None


def desk_program():
    """Use the MeshTor desk with the bundled version. Honor user upgrades."""
    current = program()
    if current == str(BUNDLED / "bin/agent-garrett") and DESK.is_file():
        return str(DESK)
    return current


def environment(profile, channel=None):
    env = os.environ.copy()
    if rendering.software():
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    for key in list(env):
        if (key.startswith(("NL_", "MESHTOR_GARRETT_", "GARRETT_TOR_")) or key.lower().endswith("_proxy")
                or key in ("MESHTOR_DESK_PALETTE", "MESHTOR_PANEL_HEIGHT")):
            env.pop(key)
    runtime = Path("/run/user") / str(os.getuid())
    if (runtime / "meshtor-desk.palette").is_file():
        env["MESHTOR_DESK_PALETTE"] = str(runtime / "meshtor-desk.palette")
        env["MESHTOR_PANEL_HEIGHT"] = str(PANEL_HEIGHT)
    env.update(NEURON_LOOPS_DATA=str(profile), NL_BIND="127.0.0.1", NL_TUNNEL="0", NL_PORT=str(PORT),
               PATH=f"{LIB}/garrett_open:/usr/local/bin:/usr/bin:/bin",
               BROWSER=str(LIB / "garrett_open/xdg-open"))
    for name, val in (("ALL_PROXY", "socks5h://127.0.0.1:9150"),
                      ("HTTPS_PROXY", "socks5h://127.0.0.1:9150"),
                      ("FTP_PROXY", "socks5h://127.0.0.1:9150"),
                      ("HTTP_PROXY", "socks5h://127.0.0.1:9150"),
                      ("NO_PROXY", "127.0.0.1,localhost,::1")):
        env[name] = env[name.lower()] = val
    if channel:
        env["MESHTOR_GARRETT_SOCKET"] = str(channel)
    return env


def prepare(profile):
    plugin = profile / "plugins" / "meshtor"
    plugin.mkdir(mode=0o700, parents=True, exist_ok=True)
    for directory in (profile, plugin.parent, plugin):
        if directory.is_symlink() or directory.stat().st_uid != os.getuid():
            raise ValueError()
        directory.chmod(0o700)
    target = plugin / "plugin.lua"
    data = (LIB / "garrett_plugin.lua").read_bytes()
    if target.is_symlink():
        raise ValueError()
    if not target.exists():
        with target.open("xb") as f:
            f.write(data)
    else:
        # Older installations differ only in the label for Web. Preserve
        # their copy and continue rejecting any change to executable content.
        legacy = data.replace(b'description = "Web tabs', b'description = "MeshTor Web tabs', 1)
        if target.read_bytes() not in (data, legacy):
            raise ValueError("Local plugin changed")


def start(profile):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, GLib
    from garrett_bridge import Session
    from garrett_editor import Editor
    import feedback
    window = Gtk.Window(title="Tool selection", role="garrett-tools")
    window.get_accessible().set_description("Choose which tools Agent Garrett can use this session.")
    feedback.watch(window)
    theme = desktop_print.palette(appearance.read(), desktop_print.active())
    tools_icon = theme.app_icon("tools")
    window.set_icon_from_file(tools_icon)
    window.set_default_size(544, 500)
    window.set_position(Gtk.WindowPosition.CENTER)
    css = Gtk.CssProvider()
    accent, bg, panel, edge = theme.accent, theme.bg, theme.panel, theme.edge
    css.load_from_data((appearance.gtk_css(theme) + f"""
        window, viewport, scrolledwindow {{ background:{bg};color:{theme.text};border:0; }}
        #detail {{color:{theme.muted};}}
        #name {{font:bold 26px '{theme.heading}';}}
        #permissions {{background:{panel};border:1px solid {edge};border-radius:2px;padding:10px;}}
        #actions {{border-top:1px solid {edge};padding:14px 20px;}}
        button {{background:{panel};border:1px solid {edge};padding:9px;color:{theme.text};}}
        button:focus, button:hover {{border-color:{accent};}}
        #actions button, #actions button label {{font-weight:normal;transition:none;}}
        #start {{background:{accent};border-color:{accent};color:{bg};}}
        #start:hover {{background:{theme.muted if theme.text == accent else theme.text};}}
        #stop-control {{border-color:{accent};color:{accent};}}
        #stop-control:hover {{background:{accent};color:{bg};}}
        #stop-control:disabled {{background:{panel};border-color:{edge};color:#999999;}}
        checkbutton {{color:{theme.text};padding:4px;}}
        checkbutton:disabled {{color:#999999;}}
        checkbutton check:checked {{color:{bg};background:{accent};border-color:{accent};}}
    """).encode())
    Gtk.StyleContext.add_provider_for_screen(window.get_screen(), css, 700)
    shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(shell)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_shadow_type(Gtk.ShadowType.NONE)
    scroll.set_min_content_height(120)
    shell.pack_start(scroll, True, True, 0)
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=20)
    scroll.add(frame)

    def label(text, name="copy", parent=frame):
        item = Gtk.Label(label=text, xalign=0, name=name, wrap=True, max_width_chars=55)
        parent.pack_start(item, False, False, 0)
        return item

    header = Gtk.Box(spacing=13)
    frame.pack_start(header, False, False, 0)
    from gi.repository import GdkPixbuf
    icon = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(tools_icon, 48, 48))
    header.pack_start(icon, False, False, 0)
    title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    header.pack_start(title, True, True, 0)
    label(window.get_title(), "name", title)
    notice = label("Choose Sign in with Agent Garrett to use or create private keys. Hosted chat uses MeshTor and may use credits. If Tor drops, requests stay offline.")
    label("Local mode needs your own model. Choose it under Models in Settings. A model running on this computer needs no cloud login. A remote provider can see your prompts. Garrett remembers the mode.", "detail")
    options = Gtk.Box(name="permissions", orientation=Gtk.Orientation.VERTICAL, spacing=3)
    frame.pack_start(options, False, False, 0)

    def option(text):
        item = Gtk.CheckButton(label=text)
        item.get_child().set_line_wrap(True)
        item.get_child().set_max_width_chars(44)
        options.pack_start(item, False, False, 0)
        return item

    access = option("Allow desktop and browser control this session")
    edit = option("Allow edits in Neovim in ~/Projects/Garrett")
    edit.set_sensitive(False)

    def toggle(button):
        edit.set_sensitive(button.get_active())
        if not button.get_active():
            edit.set_active(False)

    access.connect("toggled", toggle)
    note = label("Garrett’s own tools run as you. Desktop control can open apps, move windows and read Garrett tabs. Keep personal logins separate. Shared code may leave this device. Review edits before saving with :w.", "detail")
    label("Encrypted disk · Local profile saved" if Path("/etc/meshtor-installed").exists() else
          "Live session · Local profile clears at shutdown", "detail")
    buttons = Gtk.Box(name="actions", spacing=10, homogeneous=True)
    shell.pack_end(buttons, False, False, 0)
    local = Gtk.Button(label="Local mode")
    feedback.hint(local, "Start Garrett with your own model. No cloud sign-in required.")
    buttons.pack_start(local, True, True, 0)
    begin = Gtk.Button(label="Open Garrett", name="start")
    buttons.pack_start(begin, True, True, 0)
    state = {"app": None, "channel": None, "temp": None}

    def revoke(*_):
        if state["channel"]:
            state["channel"].stop()
            state["channel"] = None
        if state["temp"]:
            state["temp"].cleanup()
            state["temp"] = None
        if state["app"]:
            note.set_text("MeshTor control off. Close Agent Garrett to end its own tools.")
            begin.set_sensitive(False)
            begin.set_label("Control off")

    def watch():
        app = state["app"]
        if app is None or app.poll() is None:
            return True
        state["app"] = None
        revoke()
        if app.returncode == 0:
            Gtk.main_quit()
        else:
            window.present()
            notice.set_text("Could not keep Garrett running. Close other copies and check graphics support.")
            access.set_sensitive(True)
            edit.set_sensitive(access.get_active())
            local.set_sensitive(True)
            begin.set_name("start")
            begin.set_label("Try again")
            begin.set_sensitive(True)
        return False

    def launch(source):
        if state["app"]:
            revoke()
            return
        try:
            require_mesh_lock()
        except PermissionError as error:
            notice.set_text(str(error))
            return
        try:
            prepare(profile)
            channel = None
            if access.get_active():
                temporary = tempfile.TemporaryDirectory(prefix="garrett-", dir=os.environ["XDG_RUNTIME_DIR"])
                state["temp"] = temporary
                channel = Path(temporary.name) / "desktop"
                state["channel"] = Session(channel, Editor(channel) if edit.get_active() else None)
            # The launcher may already have been open when an upgrade finished.
            command = [desk_program()]
            if source == local:
                command.append("--local")
            state["app"] = subprocess.Popen(command, env=environment(profile, channel),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ValueError, KeyError):
            revoke()
            notice.set_text("Could not open the app. Check the local profile, plugin and available space.")
            return
        notice.set_text("Choose your model under Models in Settings. Cloudflare is optional." if source == local else
                        "Sign in with Agent Garrett in the desktop app. To leave local mode, open Models in Settings.")
        local.set_sensitive(False)
        access.set_sensitive(False)
        edit.set_sensitive(False)
        begin.set_name("stop-control")
        begin.set_label("Stop control" if channel else "Control off")
        begin.set_sensitive(bool(channel))
        GLib.timeout_add(700, watch)
        window.iconify()

    def stop(*_):
        revoke()
        Gtk.main_quit()

    local.connect("clicked", launch)
    begin.connect("clicked", launch)
    window.connect("destroy", stop)
    window.show_all()
    begin.grab_focus()
    Gtk.main()
    revoke()


if __name__ == "__main__":
    try:
        require_mesh_lock()
    except PermissionError as error:
        raise SystemExit(str(error)) from None
    os.umask(0o077)
    profile = Path.home() / ".local/share/garrett/data"
    if sys.argv[1:] and sys.argv[1:] != ["--desk"]:
        executable = desk_program() if sys.argv[1:] == ["--local"] else PROGRAM
        os.execve(executable, [executable, *sys.argv[1:]], environment(profile))
    start(profile)
