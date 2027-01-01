"""Disposable Tor guest only. Stop at provider sign-in, never type into a hosted form.
Report fixed labels only. No URLs, states, identities, challenge data or credentials.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from urllib import request, error

if (__name__ != "__main__" or sys.argv[1:] not in (["--disposable", "--quick"], ["--disposable", "--fixtures"])
        or os.getuid() == 0):
    raise SystemExit("Disposable desktop only.")
sys.path.insert(0, "/usr/local/lib/meshtor")
import web
import garrett_account as account
from garrett_host import PROGRAM, environment, prepare, start
from workbench import Indicator


def report(*values):
    print("BTEST 0", *values, flush=True)


def close_window(role="garrett-sign-in"):
    for window in web.Gtk.Window.list_toplevels():
        if window.get_role() == role:
            title = window.get_title()
            window.destroy()
            return title
    # Let the fixture fail its title check instead of hanging on a missing window.
    web.Gtk.main_quit()


def tool_window_fixture():
    titles = []
    with tempfile.TemporaryDirectory() as profile:
        web.GLib.idle_add(lambda: titles.append(close_window("garrett-tools")))
        start(Path(profile))
    assert titles == ["Tool selection"]


def probe(provider, url):
    real = web.make_view
    handlers = []
    seen = set()
    paint = []
    original_message = account.page_message

    def observe(host, status, kind):
        if kind in ("form", "blank", "page", "notice", "verify", "unknown"):
            mark("display-" + kind)
        return original_message(host, status, kind)
    started = time.monotonic()

    def mark(name):
        if name not in seen:
            seen.add(name)
            report(provider, name, int(time.monotonic() - started))

    def wrap(*args, **kwargs):
        view = real(*args, **kwargs)
        if provider == "garrett":
            assert not view.get_settings().get_enable_javascript()
            mark("scripts-off")

        def ready(v, result):
            try:
                label = v.evaluate_javascript_finish(result).to_string()
                if label == "onscreen":
                    mark("onscreen")
                    label = "form"
                    if not paint:
                        paint.append(time.monotonic())
                if label in ("form", "verification", "incompatible", "denied", "request-error", "other",
                             "blank", "hidden", "waiting"):
                    mark(label)
            except Exception:
                pass

        def check():
            view.evaluate_javascript("""(() => {
                const text = document.body?.innerText || "";
                if (/invalid_request|missing a required parameter|invalid redirect|invalid_scope/i.test(text+location.pathname)) return 'request-error';
                if (/incompatible browser|network configuration/i.test(text)) return 'incompatible';
                if (/access denied|you have been blocked/i.test(text)) return 'denied';
                const field = document.querySelector('input[type=email],input[type=password],input[name=email]');
                if (field) {
                    if (location.hostname === 'agent.garrettstimpson.ca' &&
                        (!field.form || field.form.method !== 'post' ||
                         new URL(field.form.action).origin !== location.origin ||
                         new URL(field.form.action).pathname !== '/login/private' ||
                         !field.matches('input#signin-key[type=password]') ||
                         !field.form.querySelector('button:not([disabled])'))) return 'waiting';
                    // Confirm that Garrett's own stylesheet loaded, without reporting its URL or page contents.
                    if (location.hostname === 'agent.garrettstimpson.ca' &&
                        !Array.from(document.styleSheets).some(sheet =>
                            sheet.href && !sheet.disabled && new URL(sheet.href).origin === location.origin))
                        return 'waiting';
                    const b = field.getBoundingClientRect();
                    if (field.disabled || b.width < 10 || b.height < 10 ||
                        (field.checkVisibility && !field.checkVisibility({opacityProperty:true,visibilityProperty:true}))) return 'hidden';
                    if (b.top < 0 || b.bottom > innerHeight) {
                        field.scrollIntoView({block:'center'});
                        return 'waiting';
                    }
                    const rect = field.getBoundingClientRect();
                    if (document.elementFromPoint(rect.x + rect.width/2, rect.y + rect.height/2) !== field)
                        return 'hidden';
                    field.focus();
                    return document.activeElement === field ? 'onscreen' : 'hidden';
                }
                if (/security verification|verifying|human|just a moment/i.test(text)) return 'verification';
                return text.trim() ? 'other' : 'blank';
            })()""", -1, "MeshTorAccountTest", None, None, ready)
            return True

        def response(_, choice, kind):
            if kind == web.WK.PolicyDecisionType.RESPONSE:
                reply = choice.get_response()
                if choice.is_main_frame_main_resource():
                    mark("document-" + str(reply.get_status_code()))
                elif web.verification_frame(reply.get_uri()):
                    mark("widget-" + str(reply.get_status_code()))
            return False

        view.connect("decide-policy", response)
        view.connect("web-process-terminated", lambda *_: mark("terminated"))
        view.connect("load-failed", lambda *_: (mark("load-error"), False)[1])
        handlers.append(web.GLib.timeout_add(900, check))
        return view

    def stop():
        if ((not paint or time.monotonic() - paint[0] < 3) and time.monotonic() - started < 52
                and not seen.intersection({"denied", "incompatible", "request-error", "terminated"})):
            return True
        for h in handlers:
            web.GLib.source_remove(h)
        close_window()
        return False

    web.make_view = wrap
    account.page_message = observe
    try:
        web.GLib.timeout_add(500, stop)
        mark("private" if provider == "garrett" else "default")
        account.launch(url)
    finally:
        web.make_view = real
        account.page_message = original_message
    mark("end")
    return "form" in seen and not seen.intersection({"denied", "incompatible", "request-error", "terminated"})


def return_fixture(provider, scope, dest, url, expected):
    """Run real WebKit navigation and HTTP transport against an inert local reply."""
    import socket
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from unittest.mock import patch
    from urllib.parse import urlencode

    state = account.consent(url)
    supplied = {"state": state, "code": "disposable-example"}
    if provider == "garrett":
        supplied["iss"] = account.ISSUER
    target = dest + "?" + urlencode(supplied)
    forwarded = account.callback(target, state, scope)
    real = web.make_view
    calls, results, titles = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path == forwarded)
            self.send_response(200 if calls[-1] else 400)
            self.end_headers()
            self.wfile.write(expected)

        def log_message(self, *args):
            pass

    def fixture(*args, **kwargs):
        view = real(*args, **kwargs)

        def show(requested):
            assert requested == url
            if provider == "garrett":
                assert not view.get_settings().get_enable_javascript()
                # A script-free navigation must originate from the trusted consent page.
                from html import escape
                view.load_html('<!doctype html><meta http-equiv="refresh" content="1;url='
                               + escape(target, quote=True) + '"><p>Approved</p>', account.ORIGIN + "/account/private")
                return
            # Never send this fictitious authorization link to the remote service.
            # Exercise the widget's local frame types and ephemeral DOM storage
            # before returning a synthetic code. No provider data or network.
            view.load_html("""<!doctype html><title>Fixture</title><p>Local test</p>
                <iframe src="about:blank"></iframe><iframe srcdoc="<p>Child</p>"></iframe>
                <script>window.onload = () => {
                    sessionStorage.setItem("fixture", "ready");
                    if (frames[0].location.href === "about:blank" &&
                        frames[1].document.body.textContent === "Child" &&
                        sessionStorage.getItem("fixture") === "ready")
                        setTimeout(()=>location.assign(""" + json.dumps(target) + """),350);
                };</script>""", url)
        view.load_uri = show
        return view

    send = account.complete

    def sent(path):
        results.append(send(path))
        return results[-1]

    def done():
        if results or time.monotonic() - start > 8:
            titles.append(close_window())
            return False
        return True

    with HTTPServer(("127.0.0.1", account.PORT), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        pair = socket.socketpair()
        try:
            with patch.object(web, "make_view", fixture), patch.object(account, "complete", sent), \
                    patch.object(Indicator, "gate", return_value=dict(generation="a"*24, web=True)), \
                    patch.object(account, "site_route", return_value=(pair[0], "socks5://127.0.0.1:1")):
                start = time.monotonic()
                web.GLib.timeout_add(150, done)
                account.launch(url)
            return calls == [True] and results == [True] and titles == ["Web · " + provider.title()]
        finally:
            pair[0].close()
            pair[1].close()
            server.shutdown()


def blank_fixture(url):
    """No real account or network. Ensure an empty response cannot look ready."""
    import socket
    from unittest.mock import patch
    real = web.make_view
    states = []
    original = account.page_message

    def fixture(*args, **kwargs):
        view = real(*args, **kwargs)
        view.load_uri = lambda url: view.load_html("<!doctype html><body></body>", url)
        return view

    def observed(host, status, kind):
        states.append(kind)
        return original(host, status, kind)

    def done():
        if states or time.monotonic() - start > 10:
            close_window()
            return False
        return True

    owner, peer = socket.socketpair()
    with owner, peer, patch.object(web, "make_view", fixture), patch.object(account, "page_message", observed), \
            patch.object(Indicator, "gate", return_value=dict(generation="b"*24, web=True)), \
            patch.object(account, "site_route", return_value=(owner, "socks5://127.0.0.1:1")):
        start = time.monotonic()
        web.GLib.timeout_add(150, done)
        account.launch(url)
    report("empty-response", int(states == ["blank"]))
    assert states == ["blank"]


def key_fixture():
    """Exercise native copy and paste against synthetic keys. No network or form submission."""
    for account_view in (True, False):
        window = web.Gtk.Window(title="Disposable editing test")
        frame = web.Gtk.Box(orientation=web.Gtk.Orientation.VERTICAL)
        window.add(frame)
        controls = web.PrivateKeys(frame)
        view = web.make_view(False, "socks5://127.0.0.1:1", not account_view,
                             account=account.HOST if account_view else None)
        controls.attach(view)
        frame.pack_start(view, True, True, 0)
        window.show_all()
        window.present()
        clip = view.get_clipboard(web.Gdk.SELECTION_CLIPBOARD)
        clip.set_text("disposable", -1)
        html = """<!doctype html><meta http-equiv="Content-Security-Policy" content="script-src 'none'">
            <style>code {display:block;user-select:all;white-space:pre-wrap}</style>
            <code id="new-key">sample-sign-only</code><code id="new-recovery">sample-recovery-only</code>
            <input type="password" id="confirm-key">"""
        uri = account.JOIN + "/private"
        view.load_html(html, uri)
        actions = controls.row.get_children()
        stage = 0
        start = time.monotonic()

        def verify(current, result):
            nonlocal stage
            if current.evaluate_javascript_finish(result).to_boolean():
                stage = 4
                current.load_html("<p>Left setup</p>", account.JOIN)
            else:
                stage = 2

        def check():
            nonlocal stage
            if time.monotonic() - start > 10:
                web.Gtk.main_quit()
                return False
            if stage == 0 and controls.row.get_mapped():
                actions[1].clicked()
                stage = 1
            elif stage == 1 and clip.wait_for_text() == "sample-recovery-only":
                actions[0].clicked()
                stage = 2
            elif stage == 2 and clip.wait_for_text() == "sample-sign-only":
                actions[2].clicked()
                stage = 3
            elif stage == 3:
                stage = -1
                view.evaluate_javascript("document.querySelector('#confirm-key').value === 'sample-sign-only'",
                                         -1, "Fixture", None, None, verify)
            elif stage == 4 and not view.is_loading() and not controls.row.get_visible():
                stage = 5
                web.Gtk.main_quit()
                return False
            return True

        web.GLib.timeout_add(160, check)
        web.Gtk.main()
        clip.clear()
        window.destroy()
        report("account" if account_view else "web", "key-editing", stage)
        assert stage == 5


def test_returns():
    from urllib.parse import urlencode
    params = dict(response_type="code", state="b"*32, code_challenge="a"*43, code_challenge_method="S256")
    desktop = dict(client_id="gpc_11111111-1111-4111-8111-111111111111", redirect_uri=account.RETURN,
                   scope="mcp:use", resource="https://api.garrettstimpson.ca/desktop/mcp")
    dash = dict(client_id=account.CF_CLIENT, redirect_uri=account.CF_RETURN, scope="ai.read offline_access")
    for provider, scope, dest, url, msg in [
        ("garrett", account.HOST, account.RETURN, account.ORIGIN + account.AUTHORIZE + "?" + urlencode(params | desktop),
         b"Signed in to Agent Garrett"),
        ("cloudflare", account.DASH, account.CF_RETURN, account.CF_AUTHORIZE + "?" + urlencode(params | dash),
         b"Connected to Cloudflare"),
    ]:
        ok = return_fixture(provider, scope, dest, url, msg)
        report(provider, "local-return", int(ok))
        assert ok
        if provider == "cloudflare":
            blank_fixture(url)


def run(env):
    base = "http://127.0.0.1:" + env["NL_PORT"]
    client = request.build_opener(request.ProxyHandler({}), request.HTTPCookieProcessor())

    def call(path, data=None):
        payload = json.dumps(data).encode() if data is not None else None
        req = request.Request(base + "/api/v1/" + path, payload, {"Origin": base, "Content-Type": "application/json"})
        with client.open(req, timeout=72) as reply:
            return json.load(reply)

    for _ in range(30):
        time.sleep(.4)
        try:
            assert call("auth/login", {"email": env["NL_ADMIN_EMAIL"], "password": env["NL_ADMIN_PASSWORD"]})["ok"]
            break
        except error.URLError:
            pass
    else:
        raise TimeoutError
    assert call("auth/me")["authed"]
    mode = call("garrett/mode")
    assert mode["private"] and not mode["hosted"] and not mode["signed_in"]
    report("local-pass")
    if Path("/sys/class/dmi/id/product_name").read_text().startswith("Offline"):
        return
    for _ in range(150):
        time.sleep(1)
        gate = Indicator().gate()
        if gate and gate["web"]:
            break
    else:
        raise TimeoutError
    passed = True
    for name in ("garrett", "cloudflare"):
        try:
            result = call("oauth/" + name + "/start", {})
            link = result["authorize_url"]
            assert account.consent(link)
            report(name, "start-ok")
        except error.HTTPError as exc:
            passed = False
            report(name, "start-http", exc.code)
            continue
        except Exception as exc:
            passed = False
            report(name, "start-error", type(exc).__name__)
            continue
        passed = probe(name, link) and passed
    assert passed


os.umask(0o077)
tool_window_fixture()
key_fixture()
test_returns()
if sys.argv[-1] == "--fixtures":
    raise SystemExit(0)
with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as td:
    root = Path(td)
    prepare(root / "data")
    env = environment(root / "data")
    env.update(NL_ADMIN_EMAIL="qa@example.invalid", NL_ADMIN_PASSWORD=secrets.token_hex(24),
               HOME=td, NL_NO_OLLAMA_TUNE="1")
    with subprocess.Popen([PROGRAM, "--local", "--server-only"], env=env, cwd=root,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            run(env)
        except Exception as exc:
            report("exception", type(exc).__name__)
            raise
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
