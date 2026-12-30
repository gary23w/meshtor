"""Dedicated, temporary account view. No general-purpose loopback access."""
import http.client
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from destinations import address, site_route
from workbench import Indicator

HOST = "agent.garrettstimpson.ca"
ORIGIN = "https://" + HOST
AUTHORIZE = "/oauth/desktop/authorize"
PORT = 18787
PATH = "/api/v1/oauth/garrett/callback"
RETURN = f"http://127.0.0.1:{PORT}{PATH}"
JOIN = ORIGIN + "/login?" + urlencode({"return_to": "/dashboard?welcome=1&plan=agent&goal=desktop"})


def account_page(url):
    try:
        return (address(url) == url and urlsplit(url).netloc == HOST
                and url.startswith(ORIGIN + "/"))
    except (ValueError, TypeError):
        return False


def fields(url):
    if len(url) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in url):
        raise ValueError()
    parts = urlsplit(url)
    if parts.fragment or parts.username or "\\" in url:
        raise ValueError()
    params = parse_qs(parts.query, strict_parsing=True, keep_blank_values=True, max_num_fields=16)
    if any(len(v) != 1 for v in params.values()):
        raise ValueError()
    return {k: v[0] for k, v in params.items()}


def consent(url):
    if not account_page(url):
        raise ValueError()
    if urlsplit(url).path != AUTHORIZE:
        return None
    options = fields(url)
    expected = dict(response_type="code", redirect_uri=RETURN, scope="mcp:use",
                    resource="https://api.garrettstimpson.ca/desktop/mcp", code_challenge_method="S256")
    for k, v in expected.items():
        if options.pop(k, None) != v:
            raise ValueError()
    for k, pattern in (("client_id", "gpc_[0-9a-f-]{36}"), ("state", "[A-Za-z0-9_-]{32}"),
                       ("code_challenge", "[A-Za-z0-9_-]{43}")):
        if not re.fullmatch(pattern, options.get(k, "")):
            raise ValueError()
    if set(options) != {"client_id", "state", "code_challenge"}:
        raise ValueError()
    return options["state"]


def callback(url, state):
    if not state or not url.startswith(RETURN + "?"):
        raise ValueError()
    params = fields(url)
    if params.get("state") != state:
        raise ValueError()
    if set(params) == {"state", "code"} and re.fullmatch("[A-Za-z0-9._~-]{8,512}", params["code"]):
        return PATH + "?" + urlencode({"state": state, "code": params["code"]})
    if params.get("error") == "access_denied":
        return PATH + "?" + urlencode({"state": state, "error": "access_denied"})
    raise ValueError()


def complete(path):
    # The upstream app owns the one-use state, PKCE exchange and token storage.
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=70)
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        reply = conn.getresponse()
        return reply.status == 200 and b"Signed in to Agent Garrett" in reply.read(8192)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def launch(url):
    import threading
    from web import Gtk, GLib, WK, make_view
    window = Gtk.Window(title="Agent Garrett  ·  Account")
    window.set_default_size(1010, 710)
    window.maximize()
    window.set_icon_name("agent-garrett")
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(frame)
    bar = Gtk.Box(spacing=12, margin=10)
    frame.pack_start(bar, False, False, 0)
    info = Gtk.Label(label="Checking the current Internet…", xalign=0, wrap=True)
    bar.pack_start(info, True, True, 0)
    end = Gtk.Button(label="Close")
    end.connect("clicked", lambda *_: window.destroy())
    bar.pack_start(end, False, False, 0)
    session = {"owner": None, "view": None, "watch": None, "done": False}
    state = consent(url)

    def release():
        if session["watch"] is not None:
            GLib.source_remove(session["watch"])
            session["watch"] = None
        if session["owner"]:
            session["owner"].close()
            session["owner"] = None
        if session["view"]:
            view, session["view"] = session["view"], None
            view.stop_loading()
            view.destroy()

    def closed(*_):
        session["done"] = True
        release()
        Gtk.main_quit()

    def revoked(*_):
        session["watch"] = None
        release()
        info.set_text("Account closed. The Internet or web access changed.")
        return False

    def finished(ok):
        if not session["done"]:
            info.set_text("Signed in. Return to Agent Garrett." if ok else
                          "Sign-in did not finish. Start again from Agent Garrett.")
        return False

    def decide(view, decision, kind):
        nonlocal state
        if kind == WK.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        request = action.get_request()
        target = request.get_uri()
        if kind == WK.PolicyDecisionType.NAVIGATION_ACTION and account_page(target):
            decision.use()
            return True
        decision.ignore()
        try:
            if (view != session["view"] or not account_page(view.get_uri()) or
                    request.get_http_method() != "GET" or kind != WK.PolicyDecisionType.NAVIGATION_ACTION):
                raise ValueError()
            route = callback(target, state)
        except ValueError:
            info.set_text("External navigation blocked. Use email sign-in here or open other sites in Web.")
            return True
        state = None
        info.set_text("Finishing in the local app…")
        GLib.idle_add(release)
        threading.Thread(target=lambda: GLib.idle_add(finished, complete(route)), daemon=True).start()
        return True

    def present(result):
        if session["done"]:
            if result:
                result[0].close()
            return False
        if not result:
            info.set_text("Web access is unavailable. Connect to a Tor Internet with web access and try again.")
            return False
        owner, proxy = result
        session["owner"] = owner
        session["watch"] = GLib.io_add_watch(owner.fileno(), GLib.PRIORITY_DEFAULT,
            GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, revoked)
        view = make_view(False, proxy, True)
        session["view"] = view
        view.connect("decide-policy", decide)
        view.get_context().connect("download-started", lambda ctx, item: item.cancel())
        view.connect("load-failed", lambda *_: (info.set_text(
            "Could not reach the account service through Tor. Retry from the desktop app."), True)[1])
        frame.pack_start(view, True, True, 0)
        info.set_text(HOST + "   ·   Tor   ·   Temporary sign-in window   ·   Scripts enabled")
        view.show()
        view.load_uri(url)
        return False

    def connect():
        result = None
        try:
            data = Indicator().gate()
            if data and data["web"]:
                # Only the account host may receive network requests, even from page scripts.
                result = site_route(data["generation"], HOST, False)
        except (ValueError, OSError):
            pass
        GLib.idle_add(present, result)
    window.connect("destroy", closed)
    window.show_all()
    threading.Thread(target=connect, daemon=True).start()
    Gtk.main()


if __name__ == "__main__":
    try:
        launch(JOIN if sys.argv[1:] == ["--join"] else sys.argv[1])
    except (ValueError, IndexError):
        raise SystemExit("Invalid sign-in link. Start again from Agent Garrett.")
