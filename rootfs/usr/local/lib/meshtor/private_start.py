"""Optional Private boot chooser. No addresses in argv, browser history or logs."""
import http.client
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from destinations import address, onion_host, site_route
from workbench import Indicator

ENDPOINT = "/.well-known/meshtor"


def onion_invite(text, gate):
    parts = urlsplit(address(text, typed=True))
    host = parts.hostname
    if not onion_host(host) or parts.path not in ("", "/", ENDPOINT) or parts.query or parts.fragment:
        raise ValueError("Use a private v3 onion address or paste the Internet invitation.")
    if not gate or not gate["web"]:
        raise ValueError("The Tor route is starting. Try again in a moment or paste an invitation.")
    port = 443 if parts.scheme == "https" else 80
    owner, proxy = site_route(gate["generation"], host, False, port)
    try:
        # Use only the dedicated MeshTor route. No curl config, redirects, cookies or system DNS.
        url = f"{parts.scheme}://{host}{ENDPOINT}"
        result = subprocess.run([
            "/usr/bin/curl", "--disable", "--silent", "--fail", "--proxy",
            proxy.replace("socks5://", "socks5h://"), "--noproxy", "", "--proto", "=http,https",
            "--max-time", "30", "--max-filesize", "160", "--write-out", r"\n%{http_code}",
            "--config", "-"
        ], input=f'url = "{url}"\n'.encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
           timeout=32, env={"LC_ALL": "C"})
    finally:
        owner.close()
    body, _, status = result.stdout.rpartition(b"\n")
    if (result.returncode or status != b"200" or len(body) > 160 or
            not re.fullmatch(rb"mt1\.t[A-Za-z0-9_-]{64,110}", body.strip())):
        raise ValueError("No MeshTor invitation at this onion address. Check the host or paste its invitation.")
    return body.strip().decode("ascii")


class Client(Indicator):
    def request(self, method, path, *args):
        conn = http.client.HTTPConnection("127.0.0.1", 9173, timeout=6)
        try:
            conn.request(method, path, *args)
            reply = conn.getresponse()
            if reply.status not in (200, 400):
                raise ConnectionError()
            return reply.read(16384)
        finally:
            conn.close()

    def connect(self, generation, saved, text, password, save, use):
        token = text.strip()
        if not saved and not token.startswith("mt1.t"):
            token = onion_invite(token, self.gate())
        data = dict(action="private-start", generation=generation, saved=saved, token="" if saved else token,
                    password="" if saved else password, save=save, useDesign=use)
        result = self._status(json.dumps(data).encode())
        if not result.get("joined"):
            raise ValueError(result.get("error", "Could not join. Check the invitation or open Web and try again."))


def main():
    import gi
    import appearance
    import desktop_print
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    client = Client()
    joined = False
    palette = desktop_print.palette(appearance.read(), desktop_print.active())
    style = Gtk.CssProvider()
    style.load_from_data((appearance.gtk_css(palette) + f"""
        #question {{font: bold 19px '{palette.heading}'; color: {palette.text};}}
        #help {{color: {palette.muted};}}
        #join:not(:disabled) {{color: {palette.bg}; background: {palette.accent};}}
        entry {{padding: 3px 8px;}}
    """).encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 700)
    dialog = Gtk.Dialog(title="Private Internet", role="private-internet")
    dialog.set_icon_from_file(palette.app_icon("privacy"))
    dialog.set_default_size(438, 1)
    dialog.set_position(Gtk.WindowPosition.CENTER)
    dialog.set_keep_above(True)
    dialog.set_border_width(14)
    dialog.add_button("Skip", Gtk.ResponseType.CANCEL)
    connect = dialog.add_button("Join", Gtk.ResponseType.OK)
    connect.set_name("join")
    connect.set_sensitive(False)
    box = dialog.get_content_area()
    box.set_spacing(10)

    def label(text):
        line = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=49)
        box.pack_start(line, False, False, 0)
        return line

    label("Join a private Internet").set_name("question")
    select = Gtk.ComboBoxText()
    select.append("new", "Use an invitation or onion address")
    select.set_active(0)
    box.add(select)
    hint = label("Paste an invitation or enter a v3 onion address.")
    entry = Gtk.Entry(placeholder_text="mt1.t… invitation or v3 .onion address", visibility=False, max_length=320)
    password = Gtk.Entry(placeholder_text="Passphrase, if required", visibility=False, max_length=256)
    for widget in (entry, password):
        widget.set_activates_default(True)
        widget.get_accessible().set_name(widget.get_placeholder_text())
        box.add(widget)
    use = Gtk.CheckButton(label="Make this Internet’s design my default", active=True)
    save = Gtk.CheckButton(label="Save access on this encrypted installation")
    box.add(use)
    box.add(save)
    entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
    entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show or hide invitation")
    entry.connect("icon-press", lambda widget, *_: widget.set_visibility(not widget.get_visibility()))
    label("Onion hosts must provide a MeshTor invitation. You can switch designs later in Settings.").set_name("help")
    status = label("Waiting for the local service…")
    choices = {}

    def enable(*_):
        saved = select.get_active_id() != "new"
        hint.set_visible(not saved)
        entry.set_visible(not saved)
        password.set_visible(not saved)
        save.set_visible(not saved and bool(choices.get("storage")))
        connect.set_sensitive("generation" in choices and (saved or bool(entry.get_text().strip())))

    def ready(data):
        if "generation" not in data:
            status.set_text("Waiting for MeshTor. You can skip and join later in Web.")
            GLib.timeout_add_seconds(2, load)
            return
        choices.update(data)
        for key, name in choices["saved"]:
            select.append(key, name + " · " + key[:8])
        select.set_visible(bool(choices["saved"]))
        enable()
        status.hide()
        dialog.resize(438, 1)

    def load():
        def work():
            result = client._status(b'{"action":"private-choices"}')
            GLib.idle_add(ready, result)
        threading.Thread(target=work, daemon=True).start()
        return False

    def finish(message):
        nonlocal joined
        if not message:
            joined = True
            dialog.destroy()
            return
        box.set_sensitive(True)
        status.set_text(message)
        enable()

    def submit(_, response):
        if response != Gtk.ResponseType.OK:
            dialog.destroy()
            return
        key = select.get_active_id()
        args = (choices["generation"], "" if key == "new" else key, entry.get_text(),
                password.get_text(), save.get_active(), use.get_active())
        box.set_sensitive(False)
        connect.set_sensitive(False)
        status.show()
        status.set_text("Connecting through MeshTor…")

        def work():
            try:
                client.connect(*args)
            except ValueError as err:
                GLib.idle_add(finish, str(err))
            except (OSError, subprocess.SubprocessError):
                GLib.idle_add(finish, "The private route is unavailable. Check your connection and try again.")
            else:
                GLib.idle_add(finish, "")
        threading.Thread(target=work, daemon=True).start()

    dialog.connect("destroy", lambda *_: Gtk.main_quit())
    dialog.connect("response", submit)
    select.connect("changed", enable)
    entry.connect("changed", enable)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    select.hide()
    save.hide()
    entry.grab_focus()
    load()
    Gtk.main()
    return joined


if __name__ == "__main__" and main():
    subprocess.Popen(["/usr/local/bin/web"], start_new_session=True)
