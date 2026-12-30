"""An opt-in, session-scoped controller. No TCP, shell, screenshots or keyboard injection."""
import json
import os
import re
import socket
import struct
import subprocess
import threading
from queue import Queue, Empty

from gi.repository import Gdk, Gio, GLib
from destinations import address
from garrett_tools import LIMIT, validate
from workbench import Indicator

# A fixed reader in a private WebKit world. No model-supplied source, selectors,
# form values, cookie access, API bridge or page-script permission changes.
READ = r"""(() => {
 const body=document.body;
 if (!body) return '';
 const root=body.cloneNode(true);
 for(const e of root.querySelectorAll('script,style,noscript,template,form,input,select,textarea,[hidden],[contenteditable]')) e.remove();
 const links=[];
 for(const a of root.querySelectorAll('a[href]')) {
   if(links.length>=30) break;
   const text=(a.textContent||'').trim().slice(0,100);
   if(text && a.href.length<=2048) links.push([text,a.href]);
 }
 return JSON.stringify({text:root.textContent.replace(/\s+/g," ").trim().slice(0,5000),links});
})()"""


def window_list():
    data = subprocess.check_output(["/usr/bin/wmctrl", "-lx"], timeout=1, text=True, errors="replace")
    windows = {}
    for line in data.splitlines()[:96]:
        row = line.split(None, 4)
        if len(row) >= 3 and row[1] != "-1" and re.fullmatch("0x[0-9a-fA-F]{8}", row[0]):
            windows[row[0]] = row[2][:96]
    return windows


def desktop(args):
    action = args["action"]
    if action == "status":
        data = Indicator().read()
        return {"tor_ready": data.get("web") is True}
    if action in ("apps", "launch"):
        apps = {p.get_id(): p for p in Gio.AppInfo.get_all()
                if p.get_id() and p.should_show() and p.get_id() != "agent-garrett.desktop"}
        if action == "apps":
            return {"apps": sorted(apps)[:160]}
        item = apps.get(args["app"])
        if not item:
            raise ValueError()
        item.launch([], Gdk.Display.get_default().get_app_launch_context())
        return {"opened": item.get_display_name()}
    windows = window_list()
    if action == "windows":
        return {"windows": windows}
    window = args["window"]
    if window not in windows:
        raise ValueError()
    def wm(*cmd):
        subprocess.run(["/usr/bin/wmctrl", "-i", *cmd], check=True, timeout=1)
    wm("-a", window)
    if action != "focus":
        operation = "add" if action == "maximize" else "remove"
        wm("-r", window, "-b", operation + ",maximized_vert,maximized_horz")
        if action in ("left", "right"):
            box = Gdk.Display.get_default().get_primary_monitor()
            if not box:
                box = Gdk.Display.get_default().get_monitor(0)
            bounds = box.get_workarea()
            width = bounds.width // 2
            x = bounds.x + (width if action == "right" else 0)
            wm("-r", window, "-e", f"0,{x},{bounds.y},{width-4},{bounds.height-28}")
    return {"arranged": window}


class Session:
    def __init__(self, channel, editor=None):
        self.editor = editor
        self.window = None
        self.active = True
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(channel))
        os.chmod(channel, 0o600)
        self.listener.listen(4)
        self.listener.settimeout(.5)
        threading.Thread(target=self.listen, daemon=True).start()

    def stop(self):
        self.active = False
        self.listener.close()
        if self.editor:
            self.editor.stop()
        if self.window and self.window.pages:
            self.window.window.destroy()
        self.window = None

    def listen(self):
        while self.active:
            try:
                conn, _ = self.listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(2)
                    _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    if uid != os.getuid():
                        continue
                    line = conn.makefile("rb").readline(LIMIT + 1)
                    if not line.endswith(b"\n") or len(line) > LIMIT:
                        continue
                    name, args = json.loads(line)
                    validate(name, args)
                    out = Queue()
                    if name == "neovim":
                        out.put(self.editor.call(args) if self.editor else {"error": "Neovim access is off."})
                    elif name == "desktop" and args["action"] == "status":
                        out.put(desktop(args))
                    else:
                        GLib.idle_add(self.dispatch, name, args, out.put)
                    result = out.get(timeout=8)
                    if self.active:
                        conn.sendall(json.dumps(result).encode() + b"\n")
                except (OSError, ValueError, TypeError, KeyError, Empty, RecursionError):
                    continue

    def dispatch(self, name, args, reply):
        if not self.active:
            return False
        try:
            if name == "desktop":
                reply(desktop(args))
            else:
                self.browser(args, reply)
        except (KeyError, ValueError, IndexError, TypeError, subprocess.SubprocessError, OSError, GLib.Error):
            reply({"error": "Item unavailable, invalid input or action refused."})
        return False

    def browser(self, args, reply):
        action = args["action"]
        url = address(args["url"], typed=True) if args.get("url") else None
        if action == "new":
            if not self.window or not self.window.pages:
                from web import WebTabs
                self.window = WebTabs(url, quick=True, managed=True)
                tab = self.window.current()
            else:
                tab = self.window.add(url)
            if tab:
                self.window.window.present()
            reply({"tab": tab.number, "opening": bool(url)} if tab else {"error": "Six tabs already open."})
            return
        pages = self.window.pages if self.window else {}
        if action == "tabs":
            reply({"tabs": [{"tab": p.number, "selected": p is self.window.current(),
                             "host": p.scope[1] if p.scope else "",
                             "busy": bool(p.pending or p.initial or (p.site and p.site.is_loading()))}
                            for p in pages.values()]})
            return
        if not pages:
            raise ValueError()
        p = self.window.current()
        if "tab" in args:
            p = next((t for t in pages.values() if t.number == args["tab"]), None)
        if not p:
            raise ValueError()
        if action == "close":
            self.window.remove(p)
            reply({"closed": p.number})
            return
        self.window.book.set_current_page(self.window.book.page_num(p.box))
        self.window.window.present()
        if action == "navigate":
            p.submit(url)
        elif action == "back":
            p.previous()
        elif action == "reload":
            p.reload()
        elif action == "select":
            pass
        elif not p.site or p.site.is_loading() or not p.enabled:
            reply({"error": "Open a website and wait for it to finish."})
            return
        elif action == "find":
            p.show_find()
            p.find.set_text(args["text"])
        elif action == "follow":
            view, uri, links = getattr(p, "link_list", (None, None, []))
            if view is not p.site or uri != view.get_uri():
                raise ValueError()
            p.submit(links[args["link"] - 1])
        elif action == "read":
            def finished(view, result, *_):
                try:
                    if not self.active or p.closed or view != p.site or not p.enabled or view.get_uri() != uri:
                        raise ValueError()
                    page = json.loads(view.evaluate_javascript_finish(result).to_string())
                    allowed, targets = [], []
                    for text, target in page["links"]:
                        try:
                            targets.append(address(target))
                            allowed.append({"link": len(targets), "text": text, "host": target.split("/")[2]})
                        except ValueError:
                            continue
                    p.link_list = (view, uri, targets)
                    reply({"untrusted_page_text": page["text"], "links": allowed})
                except (GLib.Error, TypeError, ValueError, KeyError):
                    reply({"error": "The current page could not be read."})
            uri = p.site.get_uri()
            p.site.evaluate_javascript(READ, -1, "MeshTorReader", None, None, finished, None)
            return
        else:
            raise ValueError()
        reply({"tab": p.number, "action": action})
