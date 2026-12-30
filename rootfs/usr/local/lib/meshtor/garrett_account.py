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


# Only the dedicated Garrett view uses these local styles. The
# provider still owns every document, form, cookie and submission.
SIMPLE_CSS = """
body { margin: 1.5rem auto; padding: 0 1rem; max-width: 40rem; background:#141114;
       color:#faf4ef; font: 16px/1.5 sans-serif; overflow-wrap:anywhere; }
a { color:#ffad78; }
input:not([type=hidden]), button, .button { box-sizing:border-box; display:block; width:100%;
       padding:.75rem; margin:.65rem 0; border-radius:.4rem; border:1px solid #9d8478;
       font:inherit; background:#261e21; color:#faf4ef; }
input[type=checkbox], input[type=radio] { width:auto; display:inline; }
button[type=submit] {
    appearance:none !important; -webkit-appearance:none !important;
    background:#ff873f !important; color:#110f13 !important;
    border-color:#ff873f; cursor:pointer;
}
button[type=submit]:enabled:hover { background:#ffb582 !important; }
button[type=submit]:disabled { cursor:default; }
html { background:#141114; color-scheme:dark; }
.consumer-signin .social-signin, .consumer-signin .auth-header { display:none !important; }
.auth-skip:not(:focus) { position:absolute; left:-9999px; }
.invite-main { margin:2rem auto; }
h1 { line-height:1.15; font-size:1.7rem; }
.eyebrow { color:#ff9857; font-size:.85rem; }
.signin-form { margin:1rem 0; background:#20191b; padding:1.1rem; border-radius:.6rem; }
.signin-form input[type=email], .signin-form input[autocomplete=one-time-code] {
    appearance:none !important; -webkit-appearance:none !important;
    background:#100d10 !important; color:#faf4ef !important; caret-color:#ff9857;
}
.signin-form input:focus, .signin-form button:focus {
    outline:2px solid #76f2c7 !important; outline-offset:2px;
}
details,summary { padding:.35rem 0; }
.auth-footer a { margin-right:1rem; }
.signin-error { border-left:3px solid #ff9857; padding-left:1rem; }
button:disabled { opacity:.7; }
:focus { outline:3px solid #76f2c7; outline-offset:2px; }
svg, img { max-width:100%; max-height:40px; }
[hidden], html:not([data-passkey-signin]) #passkey-signin { display:none !important; }
header,footer,aside { margin:1rem 0; }
"""


# Evaluate in an isolated world. Return only a category, never page text,
# URLs, field contents, cookie values or the provider's verification data.
PAGE_STATE = r"""(() => {
    const visible = el => !!el && !!el.getClientRects().length &&
        (!el.checkVisibility || el.checkVisibility({opacityProperty:true, visibilityProperty:true}));
    const any = selector => Array.from(document.querySelectorAll(selector)).some(visible);
    if (!visible(document.body)) return 'blank';
    if (any('[role=alert],.signin-error')) return 'notice';
    if (any('input[autocomplete=one-time-code],input[name=code]')) return 'code';
    if (any('input[type=email]:enabled,input[type=password]:enabled,input[name=email]:enabled'))
        return 'form';
    if (any('iframe[src^="https://challenges.cloudflare.com/"],#challenge-running,#challenge-stage'))
        return 'verify';
    if (any('form button,a[href]') || document.body.innerText.trim()) return 'page';
    return 'blank';
})()"""


def page_message(host, status, kind):
    if kind == "verify":
        return "Complete the provider’s verification here. Some connections may be declined."
    if status == 429:
        return "Too many requests. Wait before trying again."
    if status in (401, 403):
        return "The provider restricted this request. Check the page for verification or next steps."
    if status >= 500:
        return "The sign-in service is unavailable. Try again later."
    if status >= 400:
        return "The provider declined this request. Check the page or start again from the app."
    if kind == "notice":
        return "Check the message on the page before continuing."
    if kind == "code":
        return "Enter the code in this window. Keep this session open."
    if kind == "form":
        return ("Use your email address. Other sign-in providers require an external browser."
                if host == HOST else "Optional provider. Local models need no Cloudflare account.")
    if kind in ("blank", "unknown"):
        return "No sign-in content detected. Check the page or restart sign-in."
    return "Review this page to continue."


def launch(url, *, simple=None):
    import threading
    from web import Gtk, GLib, WK, make_view
    state = consent(url)
    host = urlsplit(url).hostname
    if simple is None:
        simple = host == HOST
    provider = "Cloudflare" if host == DASH else "Agent Garrett"
    if simple and host != HOST:
        raise ValueError()
    window = Gtk.Window(title=provider + " · Sign in")
    window.set_default_size(1010, 710)
    window.maximize()
    window.set_icon_name("agent-garrett")
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(frame)
    bar = Gtk.Box(spacing=12, margin=10)
    frame.pack_start(bar, False, False, 0)
    spinner = Gtk.Spinner()
    bar.pack_start(spinner, False, False, 0)
    info = Gtk.Label(label="Checking the current Internet…", xalign=0, wrap=True)
    bar.pack_start(info, True, True, 0)
    switch = Gtk.Button(label="Full page" if simple else "Simple view")
    switch.set_tooltip_text("Restart Garrett sign-in with different styling. Entered details will clear.")
    if host == HOST:
        bar.pack_start(switch, False, False, 0)
    again = Gtk.Button(label="Restart sign-in")
    again.set_tooltip_text("Start a fresh session. Entered details will clear. No form will be resent.")
    bar.pack_start(again, False, False, 0)
    end = Gtk.Button(label="Close")
    end.connect("clicked", lambda *_: window.destroy())
    bar.pack_start(end, False, False, 0)
    progress = Gtk.ProgressBar()
    frame.pack_start(progress, False, False, 0)
    # A native recovery area stays outside the provider document. It never
    # covers a challenge or a late-arriving form and never accepts secrets.
    recovery = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, margin=18)
    recovery.set_no_show_all(True)
    frame.pack_start(recovery, False, False, 0)
    heading = Gtk.Label(xalign=0, wrap=True)
    heading.set_markup("<b>Having trouble signing in?</b>")
    recovery.pack_start(heading, False, False, 0)
    recovery.pack_start(Gtk.Label(xalign=0, wrap=True, label=(
        ("Full page uses Garrett’s original layout. Simple view uses local styling. "
         if host == HOST else "Local models can run without a Cloudflare login. ") +
        "Restarting clears this window. It won’t resend a form or request another code.")), False, False, 0)
    for row in recovery.get_children():
        row.show()
    session = {"owner": None, "view": None, "watch": None, "done": False,
               "generation": None, "simple": simple, "failed": False, "committed": None, "status": 0}

    def controls(enabled, *, busy=False):
        again.set_sensitive(enabled)
        switch.set_sensitive(enabled)
        if busy:
            spinner.start()
        else:
            spinner.stop()
            progress.set_fraction(0)

    def stop_check():
        session["check_id"] = object()
        if session.get("timer") is not None:
            GLib.source_remove(session["timer"])
            session["timer"] = None

    def inspect(view, attempt=0):
        session["timer"] = None
        ticket = session["check_id"]

        def ready(current, result):
            if (ticket is not session["check_id"] or current != session["view"]
                    or session.get("finishing") or session["failed"] or session["done"]):
                return
            try:
                kind = current.evaluate_javascript_finish(result).to_string()
            except GLib.Error:
                kind = "unknown"
            status = session["status"]
            pending = kind in ("blank", "unknown")
            if not pending or attempt >= 3 or status >= 400:
                info.set_text(host + "  ·  " + page_message(host, status, kind))
            elif pending:
                info.set_text(host + "  ·  Waiting for the page to display…")
            recovery.set_visible(pending and (attempt >= 3 or status >= 400))
            if pending:
                current.queue_draw()
            # Client-rendered forms can arrive after FINISHED. Never replay
            # a navigation, rotate a route or dismiss a provider challenge.
            if attempt < 5 and (pending or kind in ("verify", "page")):
                session["timer"] = GLib.timeout_add((350, 800, 1600, 3000, 6000)[attempt],
                                                    inspect, current, attempt + 1)

        view.evaluate_javascript(PAGE_STATE, -1, "MeshTorSignIn", None, None, ready)
        return False

    def release():
        stop_check()
        recovery.hide()
        session["committed"] = None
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
        controls(False)
        release()
        info.set_text("Account closed. The Internet or web access changed.")
        return False

    def finished(ok):
        if not session["done"]:
            controls(False)
            info.set_text("Signed in. Return to Agent Garrett." if ok else
                          "Sign-in did not finish. Start again from Agent Garrett.")
        return False

    def decide(view, decision, kind):
        nonlocal state
        if view != session["view"] or session.get("finishing"):
            decision.ignore()
            return True
        if kind == WK.PolicyDecisionType.RESPONSE:
            uri = decision.get_response().get_uri()
            if account_page(uri, host):
                if decision.is_main_frame_main_resource():
                    session["status"] = decision.get_response().get_status_code()
                return False
            if not decision.is_main_frame_main_resource() and verification_frame(uri):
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
        controls(False, busy=True)
        session["finishing"] = True
        info.set_text("Finishing in the local app…")
        GLib.idle_add(release)
        threading.Thread(target=lambda: GLib.idle_add(finished, complete(route)), daemon=True).start()
        return True

    def problem(view, message):
        if view == session["view"] and not session.get("finishing"):
            stop_check()
            session["failed"] = True
            recovery.show()
            controls(True)
            info.set_text(message)

    def failed(view, event, uri, error):
        if not error.matches(WK.network_error_quark(), WK.NetworkError.CANCELLED):
            problem(view, "Couldn’t load " + host + ". Check the connection or restart sign-in.")
        return True

    def changed(view, event):
        if view != session["view"] or session.get("finishing"):
            return
        if event == WK.LoadEvent.STARTED:
            stop_check()
            recovery.hide()
            session.update(failed=False, status=0)
            controls(True, busy=True)
            info.set_text("Opening " + host + "…")
        elif event == WK.LoadEvent.COMMITTED:
            session["committed"] = view.get_uri()
            info.set_text(host + "  ·  Loading the page…")
            # A slow stylesheet or secondary resource can hold FINISHED back
            # long after the main document arrived.
            stop_check()
            session["timer"] = GLib.timeout_add(4000, inspect, view)
        elif event == WK.LoadEvent.FINISHED and not session["failed"]:
            controls(True)
            if not account_page(session["committed"], host):
                problem(view, "No sign-in page opened. Start again from the app.")
                return
            stop_check()
            inspect(view)

    def advanced(view, *_):
        if view == session["view"] and view.is_loading() and not session.get("finishing"):
            progress.set_fraction(view.get_estimated_load_progress())

    def present(result, generation):
        if session["done"]:
            if result:
                result[0].close()
            return False
        if session["generation"] and session["generation"] != generation:
            if result:
                result[0].close()
            controls(False)
            info.set_text("Internet changed. Start again from Agent Garrett.")
            return False
        if not result:
            controls(True)
            recovery.show()
            info.set_text("Web access is unavailable. Check Internets and restart sign-in.")
            return False
        owner, proxy = result
        session.update(owner=owner, generation=generation)
        session["watch"] = GLib.io_add_watch(owner.fileno(), GLib.PRIORITY_DEFAULT,
            GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, revoked)
        view = make_view(False, proxy, True, account=host, simple=session["simple"])
        session["view"] = view
        if session["simple"]:
            from web import Gdk
            color = Gdk.RGBA()
            color.parse("#141114")
            view.set_background_color(color)
            sheet = WK.UserStyleSheet.new(SIMPLE_CSS, WK.UserContentInjectedFrames.TOP_FRAME,
                                          WK.UserStyleLevel.USER, [ORIGIN + "/*"], None)
            view.get_user_content_manager().add_style_sheet(sheet)
        view.connect("decide-policy", decide)
        view.connect("load-changed", changed)
        view.connect("notify::estimated-load-progress", advanced)
        view.get_context().connect("download-started", lambda ctx, item: item.cancel())
        view.connect("load-failed", failed)
        view.connect("web-process-terminated", lambda v, *_: problem(
            v, "The sign-in page closed unexpectedly. Restart sign-in to try again."))
        frame.pack_start(view, True, True, 0)
        view.show()
        controls(True, busy=True)
        # Retrying always starts over at the validated initial GET.
        view.load_uri(url)
        return False

    def connect():
        result = generation = None
        try:
            data = Indicator().gate()
            if data and data["web"]:
                generation = data["generation"]
                if not session["generation"] or session["generation"] == generation:
                    result = site_route(generation, host, False, account=True)
        except (ValueError, OSError, KeyError):
            pass
        GLib.idle_add(present, result, generation)

    def restart(button=None):
        if session["done"] or session.get("finishing"):
            return
        if button == switch and host == HOST:
            session["simple"] = not session["simple"]
            switch.set_label("Full page" if session["simple"] else "Simple view")
        controls(False, busy=True)
        release()
        info.set_text("Opening " + host + "…")
        threading.Thread(target=connect, daemon=True).start()

    switch.connect("clicked", restart)
    again.connect("clicked", restart)
    window.connect("destroy", closed)
    window.show_all()
    restart()
    Gtk.main()


if __name__ == "__main__":
    try:
        launch(JOIN if sys.argv[1:] == ["--join"] else sys.argv[1])
    except (ValueError, IndexError):
        raise SystemExit("Invalid sign-in link. Start again from Agent Garrett.")
