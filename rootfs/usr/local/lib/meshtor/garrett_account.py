"""Dedicated, temporary account view. No general-purpose loopback access."""
import http.client
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from destinations import ACCOUNT_PORT, RETURNS, GARRETT, DASH, address, site_route, verification_frame
from workbench import Indicator

HOST = GARRETT
ORIGIN = "https://" + HOST
AUTHORIZE = "/oauth/desktop/authorize"
# The public Cloudflare client has this exact loopback port and redirect registered.
PORT = ACCOUNT_PORT
ISSUER = ORIGIN + "/oauth/desktop"
CF_RETURN = RETURNS[DASH]
CF_PATH = urlsplit(CF_RETURN).path
CF_AUTHORIZE = "https://" + DASH + "/oauth2/auth"
CF_CLIENT = "80bc327e23e901c0f92273853011e007"
RETURN = RETURNS[HOST]
PATH = urlsplit(RETURN).path
JOIN = ORIGIN + "/login?" + urlencode({"return_to": "/dashboard?welcome=1&plan=agent&goal=desktop"})


def account_page(url, host=HOST):
    try:
        return (isinstance(url, str) and host in (HOST, DASH) and address(url) == url and urlsplit(url).netloc == host
                and url.startswith("https://" + host + "/"))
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
    if account_page(url, DASH):
        if not url.startswith(CF_AUTHORIZE + "?"):
            raise ValueError()
        params = fields(url)
        expected = dict(response_type="code", redirect_uri=CF_RETURN, client_id=CF_CLIENT,
                        code_challenge_method="S256")
        if (set(params) != set(expected) | {"scope", "state", "code_challenge"}
                or any(params[k] != v for k, v in expected.items())
                or not re.fullmatch("[a-z0-9._ -]{1,1024}", params["scope"])
                or not re.fullmatch("[A-Za-z0-9_-]{32}", params["state"])
                or not re.fullmatch("[A-Za-z0-9_-]{43}", params["code_challenge"])):
            raise ValueError()
        return params["state"]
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


def callback(url, state, host=HOST):
    if host not in (HOST, DASH):
        raise ValueError()
    dest, path = (CF_RETURN, CF_PATH) if host == DASH else (RETURN, PATH)
    if not state or not url.startswith(dest + "?"):
        raise ValueError()
    params = fields(url)
    if host == HOST and params.pop("iss", None) != ISSUER:
        raise ValueError("Unexpected authorization issuer")
    if params.get("state") != state:
        raise ValueError()
    if set(params) == {"state", "code"} and re.fullmatch("[A-Za-z0-9._~-]{8,512}", params["code"]):
        return path + "?" + urlencode({"state": state, "code": params["code"]})
    if params.get("error") == "access_denied" and set(params) <= {"state", "error", "error_description"}:
        return path + "?" + urlencode({"state": state, "error": "access_denied"})
    raise ValueError()


def complete(path):
    # The upstream app owns the one-use state, PKCE exchange and token storage.
    resource = path.partition("?")[0]
    if resource not in (PATH, CF_PATH):
        return False
    success = b"Connected to Cloudflare" if resource == CF_PATH else b"Signed in to Agent Garrett"
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=70)
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        reply = conn.getresponse()
        return reply.status == 200 and success in reply.read(8192)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def launch(url):
    import threading
    from web import Gtk, GLib, WK, make_view
    state = consent(url)
    host = urlsplit(url).hostname
    provider = "Cloudflare" if host == DASH else "Agent Garrett"
    window = Gtk.Window(title=provider + " · Sign in")
    window.set_default_size(1010, 710)
    window.maximize()
    window.set_icon_name("agent-garrett")
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(frame)
    bar = Gtk.Box(spacing=12, margin=10)
    frame.pack_start(bar, False, False, 0)
    info = Gtk.Label(label="Checking the current Internet…", xalign=0, wrap=True)
    bar.pack_start(info, True, True, 0)
    again = Gtk.Button(label="Try again")
    again.set_no_show_all(True)
    bar.pack_start(again, False, False, 0)
    end = Gtk.Button(label="Close")
    end.connect("clicked", lambda *_: window.destroy())
    bar.pack_start(end, False, False, 0)
    session = {"owner": None, "view": None, "watch": None, "done": False}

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
        again.hide()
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
            uri = decision.get_response().get_uri()
            if account_page(uri, host) or (not decision.is_main_frame_main_resource() and verification_frame(uri)):
                return False
            decision.ignore()
            return True
        action = decision.get_navigation_action()
        request = action.get_request()
        target = request.get_uri()
        if kind == WK.PolicyDecisionType.NAVIGATION_ACTION and (
                account_page(target, host) or verification_frame(target)):
            decision.use()
            return True
        decision.ignore()
        try:
            if (view != session["view"] or not account_page(session.get("committed"), host) or
                    request.get_http_method() != "GET" or kind != WK.PolicyDecisionType.NAVIGATION_ACTION):
                raise ValueError()
            route = callback(target, state, host)
        except ValueError:
            if action.is_user_gesture() or action.is_redirect():
                info.set_text("Stay on " + host + " to sign in. Other sites can be opened in Web.")
            return True
        state = None
        again.hide()
        session["finishing"] = True
        info.set_text("Finishing in the local app…")
        GLib.idle_add(release)
        threading.Thread(target=lambda: GLib.idle_add(finished, complete(route)), daemon=True).start()
        return True

    def failed(view, event, uri, error):
        if (view == session["view"] and not session.get("finishing")
                and not error.matches(WK.network_error_quark(), WK.NetworkError.CANCELLED)):
            info.set_text("Couldn’t load " + host + ". Try again to restart sign-in.")
            again.show()
        return True

    def reload(*_):
        view = session["view"]
        if view and not session.get("finishing"):
            session["committed"] = None
            again.hide()
            info.set_text(host + "  ·  Private sign-in")
            # Only the initial GET may be retried here. Never replay a form.
            view.load_uri(url)

    again.connect("clicked", reload)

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
        view = make_view(False, proxy, True, account=host)
        session["view"] = view
        view.connect("decide-policy", decide)
        view.connect("load-changed", lambda v, event:
                     session.update(committed=v.get_uri()) if event == WK.LoadEvent.COMMITTED else None)
        view.get_context().connect("download-started", lambda ctx, item: item.cancel())
        view.connect("load-failed", failed)
        view.connect("web-process-terminated", lambda *_: (
            info.set_text("This sign-in page closed unexpectedly. Try again to restart sign-in."), again.show()))
        frame.pack_start(view, True, True, 0)
        view.show()
        reload()
        return False

    def connect():
        result = None
        try:
            data = Indicator().gate()
            if data and data["web"]:
                # Match the renderer policy with a gateway allowlist, including the verification frame.
                result = site_route(data["generation"], host, False, account=True)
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
