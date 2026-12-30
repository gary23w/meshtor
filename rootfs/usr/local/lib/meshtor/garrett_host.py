"""Launch the official desktop harness as the logged-in user, on explicit request."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
from garrett_account import PORT

PROGRAM = "/opt/agent-garrett/bin/agent-garrett"


def environment(profile, channel=None):
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(("NL_", "MESHTOR_GARRETT_")) or key.lower().endswith("_proxy"):
            env.pop(key)
    env.update(NEURON_LOOPS_DATA=str(profile), NL_BIND="127.0.0.1", NL_TUNNEL="0", NL_PORT=str(PORT),
               PATH=f"{LIB}/garrett_open:/usr/local/bin:/usr/bin:/bin",
               BROWSER=str(LIB / "garrett_open/xdg-open"))
    for name, val in (("ALL_PROXY", "socks5h://127.0.0.1:9150"),
                      ("HTTPS_PROXY", "socks5h://127.0.0.1:9150"),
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
    elif target.read_bytes() != data:
        raise ValueError("Local plugin changed")


def start(profile):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, GLib
    from garrett_bridge import Session
    from garrett_editor import Editor
    import appearance
    window = Gtk.Window(title="Agent Garrett  ·  MeshTor OS")
    window.set_icon_name("agent-garrett")
    window.set_default_size(535, 370)
    window.set_position(Gtk.WindowPosition.CENTER)
    css = Gtk.CssProvider()
    accent = "#76f2c7" if appearance.read() == "Standard" else "#ff8039"
    css.load_from_data(f"""
        window {{ background:#110f13;color:#faf4ef; }}
        #tag {{ color:{accent};font:bold 12px 'DejaVu Sans';letter-spacing:2px; }}
        #name {{font:bold 29px 'Chakra Petch'; }}
        button {{ background:#241f23;border:1px solid #544648;padding:10px;color:#faf4ef; }}
        button:focus, button:hover {{border-color:{accent};}}
        #start {{ background:{accent};color:#110f13;font-weight:bold; }}
        checkbutton {{ color:#faf4ef; }}
    """.encode())
    Gtk.StyleContext.add_provider_for_screen(window.get_screen(), css, 700)
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13, margin=24)
    window.add(frame)

    def label(text, name="copy"):
        item = Gtk.Label(label=text, xalign=0, name=name, wrap=True, max_width_chars=59)
        frame.pack_start(item, False, False, 0)
        return item

    label("MESHTOR OS    /    ASSISTANT", "tag")
    label("Agent Garrett", "name")
    notice = label("Sign in from the app, or create an account by email. Hosted chat sends prompts and tool results to Garrett over Tor and may use credits. Signing in identifies you to the service.")
    access = Gtk.CheckButton(label="Enable MeshTor desktop and browser tools for this session")
    frame.pack_start(access, False, False, 0)
    edit = Gtk.CheckButton(label="Also edit code in Neovim   ·   ~/Projects/Garrett")
    edit.set_sensitive(False)
    access.connect("toggled", lambda b: edit.set_sensitive(b.get_active()))
    frame.pack_start(edit, False, False, 0)
    note = label("The optional tools can open apps, arrange windows and read dedicated Garrett tabs. Code shared with Garrett may leave this machine. Review edits and save in Neovim with :w. The harness also has its own local tools with your user permissions. Keep personal logins in a separate browser.")
    label("Profile on encrypted disk" if Path("/etc/meshtor-installed").exists() else
          "Live session   ·   Local profile disappears at shutdown")
    buttons = Gtk.Box(spacing=10, homogeneous=True)
    frame.pack_end(buttons, False, False, 0)
    join = Gtk.Button(label="Create account")
    begin = Gtk.Button(label="Open Garrett", name="start")
    buttons.pack_start(join, True, True, 0)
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
            begin.set_label("Try again")
            begin.set_sensitive(True)
        return False

    def create(*_):
        subprocess.Popen(["/usr/bin/python3", "-I", "-B", str(LIB / "garrett_account.py"), "--join"])

    def launch(*_):
        if state["app"]:
            revoke()
            return
        try:
            prepare(profile)
            channel = None
            if access.get_active():
                temporary = tempfile.TemporaryDirectory(prefix="garrett-", dir=os.environ["XDG_RUNTIME_DIR"])
                state["temp"] = temporary
                channel = Path(temporary.name) / "desktop"
                state["channel"] = Session(channel, Editor(channel) if edit.get_active() else None)
            state["app"] = subprocess.Popen([PROGRAM], env=environment(profile, channel),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ValueError, KeyError):
            revoke()
            notice.set_text("Could not open the app. Check the local profile, plugin and available space.")
            return
        notice.set_text("Use Sign in with Agent Garrett in the desktop app. Only its dedicated account window can complete this sign-in.")
        access.set_sensitive(False)
        edit.set_sensitive(False)
        begin.set_label("Stop control" if channel else "Control off")
        begin.set_sensitive(bool(channel))
        GLib.timeout_add(700, watch)
        window.iconify()

    def stop(*_):
        revoke()
        Gtk.main_quit()

    join.connect("clicked", create)
    begin.connect("clicked", launch)
    window.connect("destroy", stop)
    window.show_all()
    begin.grab_focus()
    Gtk.main()
    revoke()


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Open Agent Garrett as your desktop user.")
    os.umask(0o077)
    profile = Path.home() / ".local/share/garrett/data"
    if sys.argv[1:] and sys.argv[1:] != ["--desk"]:
        os.execve(PROGRAM, [PROGRAM, *sys.argv[1:]], environment(profile))
    start(profile)
