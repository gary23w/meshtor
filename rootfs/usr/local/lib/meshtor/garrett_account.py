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
JOIN = ORIGIN + "/login"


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


def private_login(url):
    """Offer Garrett's own script-free form with the original desktop return path."""
    if url == JOIN:
        return JOIN + "/private"
    if account_page(url) and consent(url):
        return JOIN + "/private?" + urlencode({"return_to": url[len(ORIGIN):]})
    return None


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


# Evaluate in an isolated world. Return only a category, never page text,
# URLs, field contents, cookie values or the provider's verification data.
PAGE_STATE = r"""(() => {
    const visible = el => !!el && !!el.getClientRects().length &&
        (!el.checkVisibility || el.checkVisibility({opacityProperty:true, visibilityProperty:true}));
    const any = selector => Array.from(document.querySelectorAll(selector)).some(visible);
    if (!visible(document.body)) return 'blank';
    if (any('iframe[src^="https://challenges.cloudflare.com/"],#challenge-running,#challenge-stage'))
        return 'verify';
    if (any('[role=alert],.signin-error')) return 'notice';
    if (any('#confirm-key') && any('code#new-key')) return 'keys';
    if (any('#signin-key')) return 'private';
    if (any('input[autocomplete=one-time-code],input[name=code]')) return 'code';
    if (any('input[type=email]:enabled,input[type=password]:enabled,input[name=email]:enabled'))
        return 'form';
    if (any('form button,a[href]') || document.body.innerText.trim()) return 'page';
    return 'blank';
})()"""


def page_message(host, status, kind):
    if kind == "verify":
        return "Complete the provider’s verification here. Some connections may be declined."
    if status == 429:
        return "Too many requests. Wait before trying again."
    if status == 403 and kind in ("blank", "page"):
        return "Access denied. No verification appeared. Try again later or use local mode."
    if status in (401, 403):
        return "The provider restricted this request. Check the page for verification or next steps."
    if status >= 500:
        return "The sign-in service is unavailable. Try again later."
    if kind == "notice":
        return "Check the message on the page before continuing."
    if status >= 400:
        return "The request failed. Check the page or restart sign-in."
    if host == HOST and kind == "keys":
        return "Save both keys separately. Confirm with the sign-in key only."
    if host == HOST and kind == "private":
        return "Use your saved sign-in key or create private keys."
    if kind == "code":
        return "Enter the code in this window. Keep this session open."
    if kind == "form":
        return ("Use your email address. Other sign-in providers require an external browser."
                if host == HOST else "Optional provider. Local models need no Cloudflare account.")
    if kind in ("blank", "unknown"):
        return "No sign-in content detected. Check the page or restart sign-in."
    return "Review this page to continue."


def failure_hint(uri, status):
    if status == 400 and account_page(uri):
        path = urlsplit(uri).path
        if path == "/login/private":
            return "Setup may have expired or the key may not match. Discard unconfirmed keys and start again."
        if path == "/auth/email/confirm":
            return "Use the latest eight-digit code in the same window that requested it."
        if path == AUTHORIZE:
            return "Start a new connection from Agent Garrett to get a fresh sign-in link."
    return "The request failed. Check the page or restart sign-in."


def launch(url):
    import threading
    from web import Gdk, Gtk, GLib, WK, PrivateKeys, make_view
    import feedback
    state = consent(url)
    host = urlsplit(url).hostname
    provider = "Cloudflare" if host == DASH else "Agent Garrett"
    window = Gtk.Window(title=provider + " · Sign in")
    feedback.watch(window)
    window.set_default_size(1010, 710)
    window.maximize()
    import appearance
    theme = appearance.THEMES[appearance.read()]
    window.set_icon_from_file(theme.app_icon("agent-garrett"))
    css = Gtk.CssProvider()
    css.load_from_data(appearance.gtk_css(theme).encode())
    Gtk.StyleContext.add_provider_for_screen(window.get_screen(), css, 700)
    frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(frame)
    bar = Gtk.Box(spacing=12, margin=10)
    frame.pack_start(bar, False, False, 0)
    spinner = Gtk.Spinner()
    bar.pack_start(spinner, False, False, 0)
    info = Gtk.Label(label="Checking the current Internet…", xalign=0, wrap=True)
    info.set_max_width_chars(42)
    bar.pack_start(info, True, True, 0)
    private_url = private_login(url)
    switch = Gtk.Button(label="Private keys")
    switch.set_no_show_all(True)
    bar.pack_start(switch, False, False, 0)
    edits = []
    for command in ("Copy", "Paste"):
        button = Gtk.Button(label=command)
        button.set_focus_on_click(False)
        button.connect("clicked", lambda _, c=command: edit(c))
        bar.pack_start(button, False, False, 0)
        edits.append(button)
    again = Gtk.Button(label="Restart sign-in")
    feedback.hint(again, "Start a fresh session. Entered details will clear. No form will be resent.")
    bar.pack_start(again, False, False, 0)
    end = Gtk.Button(label="Close")
    end.connect("clicked", lambda *_: window.destroy())
    bar.pack_start(end, False, False, 0)
    progress = Gtk.ProgressBar()
    frame.pack_start(progress, False, False, 0)
    key_bar = PrivateKeys(frame)
    # A native recovery area stays outside the provider document. It never
    # covers a challenge or a late-arriving form and never accepts secrets.
    recovery = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, margin=18)
    recovery.set_no_show_all(True)
    frame.pack_start(recovery, False, False, 0)
    heading = Gtk.Label(xalign=0, wrap=True)
    heading.set_markup("<b>Having trouble signing in?</b>")
    recovery.pack_start(heading, False, False, 0)
    hint = "Restarting clears this window. It won’t resend a form or request another code."
    if host == DASH:
        hint = "Local models can run without a Cloudflare login. " + hint
    recovery.pack_start(Gtk.Label(xalign=0, wrap=True, max_width_chars=66, label=hint), False, False, 0)
    for row in recovery.get_children():
        row.show()
    session = {"owner": None, "view": None, "watch": None, "done": False,
               "generation": None, "failed": False, "committed": None, "status": 0}

    def controls(enabled, *, busy=False):
        again.set_sensitive(enabled)
        for button in edits:
            button.set_sensitive(enabled and session["view"] is not None)
        if busy:
            spinner.start()
        else:
            spinner.stop()
            progress.set_fraction(0)

    def edit(command):
        current = session["view"]
        if (current and window.get_focus() == current and not session.get("finishing")
                and account_page(session["committed"], host)):
            current.execute_editing_command(command)
            return True
        return False

    def keys(_, event):
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        if mods == Gdk.ModifierType.CONTROL_MASK:
            command = {"c":"Copy", "v":"Paste", "x":"Cut", "a":"SelectAll"}.get(Gdk.keyval_name(event.keyval))
            if command:
                return edit(command)
        return False

    def use_private(*_):
        current = session["view"]
        if (current and private_url and switch.get_visible() and not session.get("finishing")
                and account_page(session["committed"]) and not current.is_loading()):
            switch.hide()
            current.load_uri(private_url)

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
            switch.set_visible(bool(private_url and account_page(session["committed"])
                               and kind not in ("verify", "code", "keys", "private")
                               and status not in (401, 403, 429)
                               and (urlsplit(session["committed"]).path == "/login"
                                    or pending and status == 400)))
            if not pending or attempt >= 3 or status >= 400:
                note = page_message(host, status, kind)
                if pending and status == 400:
                    note = failure_hint(session["committed"], status)
                code = f"HTTP {status}  ·  " if status >= 400 else ""
                info.set_text(host + "  ·  " + code + note)
            elif pending:
                info.set_text(host + "  ·  Waiting for the page to display…")
            recovery.set_visible(pending and (attempt >= 3 or status >= 400))
            if pending:
                current.queue_draw()
            # Client-rendered forms can arrive after FINISHED. Never replay
            # a navigation, rotate a route or dismiss a provider challenge.
            if attempt < 5 and (pending or kind in ("verify", "page", "form", "private")):
                session["timer"] = GLib.timeout_add((350, 800, 1600, 3000, 6000)[attempt],
                                                    inspect, current, attempt + 1)

        view.evaluate_javascript(PAGE_STATE, -1, "MeshTorSignIn", None, None, ready)
        return False

    def release():
        stop_check()
        switch.hide()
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
            if not decision.is_main_frame_main_resource() and verification_frame(uri, temporary=True):
                return False
            decision.ignore()
            return True
        action = decision.get_navigation_action()
        request = action.get_request()
        target = request.get_uri()
        temporary = (not action.is_user_gesture() and not action.is_redirect()
                     and account_page(view.get_uri(), host))
        if kind == WK.PolicyDecisionType.NAVIGATION_ACTION and (
                account_page(target, host) or verification_frame(target, temporary=temporary)):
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
            switch.hide()
            feedback.dismiss()
            recovery.hide()
            # A redirect can arrive before another document commits. Keep
            # the last trusted page for the callback's origin check.
            session.update(failed=False, status=0)
            controls(True, busy=True)
            info.set_text("Opening " + host + "…")
        elif event == WK.LoadEvent.COMMITTED:
            session["committed"] = view.get_uri()
            if not account_page(session["committed"], host):
                # Local documents may commit without a network response decision.
                release()
                controls(True)
                recovery.show()
                info.set_text("Sign-in left the account page. Restart sign-in.")
                return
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
        view = make_view(False, proxy, True, account=host)
        session["view"] = view
        if host == HOST:
            key_bar.attach(view)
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

    def restart(*_):
        if session["done"] or session.get("finishing"):
            return
        controls(False, busy=True)
        release()
        info.set_text("Opening " + host + "…")
        threading.Thread(target=connect, daemon=True).start()

    again.connect("clicked", restart)
    switch.connect("clicked", use_private)
    window.connect("key-press-event", keys)
    window.connect("destroy", closed)
    window.show_all()
    restart()
    Gtk.main()


if __name__ == "__main__":
    try:
        launch(JOIN if sys.argv[1:] == ["--join"] else sys.argv[1])
    except (ValueError, IndexError):
        raise SystemExit("Invalid sign-in link. Start again from Agent Garrett.")
