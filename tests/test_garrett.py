"""Local contract checks. No hosted login, display, VM or network."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import garrett_account as account
import garrett_host as host
import garrett_tools as tools
import garrett_editor as editor
from destinations import site_policy, site_route, verification_frame
from workbench import Indicator


class Profile(unittest.TestCase):
    def test_desktop_uses_the_matching_build_and_respects_upgrades(self):
        signed = str(host.BUNDLED / "bin/agent-garrett")
        with patch.object(host, "program", return_value=signed) as current, patch.object(Path, "is_file") as exists:
            exists.return_value = False
            self.assertEqual(host.desk_program(), signed)
            exists.return_value = True
            self.assertEqual(host.desk_program(), str(host.DESK))
            current.return_value = "/home/user/upgraded/bin/agent-garrett"
            self.assertEqual(host.desk_program(), current.return_value)

    def test_no_session_until_permitted(self):
        with patch.dict(os.environ, dict(HTTPS_PROXY="http://example.org", NL_TUNNEL="1",
                                         MESHTOR_GARRETT_SOCKET="/tmp/untrusted", NL_BIND="0.0.0.0")):
            env = host.environment(Path("/tmp/profile"))
        self.assertNotIn("MESHTOR_GARRETT_SOCKET", env)
        self.assertEqual(env["NL_TUNNEL"], "0")
        self.assertEqual(env["NL_BIND"], "127.0.0.1")
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "https_proxy"):
            self.assertEqual(env[key], "socks5h://127.0.0.1:9150")

    def test_cli_uses_the_installed_program_with_the_same_profile_and_proxy(self):
        from runpy import run_path
        selected = "/home/user/.local/share/meshtor/garrett/1.2.3/usr/bin/agent-garrett"
        with (
            patch.object(sys, "path", sys.path.copy()),
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, HOME=tmp),
            patch("garrett_update.program", return_value=selected),
            patch.object(os, "umask"),
            patch.object(os, "geteuid", return_value=1000),
            patch.object(sys, "argv", ["garrett", "--build-version"]),
            patch.object(os, "execve", side_effect=SystemExit) as execute,
            self.assertRaises(SystemExit),
        ):
            run_path(str(LIB / "garrett_host.py"), run_name="__main__")
        command, argv, env = execute.call_args.args
        self.assertEqual((command, argv), (selected, [selected, "--build-version"]))
        self.assertEqual(env["ALL_PROXY"], "socks5h://127.0.0.1:9150")
        self.assertEqual(env["NEURON_LOOPS_DATA"], str(Path(tmp) / ".local/share/garrett/data"))

    def test_plugin_idempotent_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "data"
            host.prepare(profile)
            host.prepare(profile)
            self.assertEqual(profile.stat().st_mode & 0o077, 0)
            local = profile / "plugins/meshtor/plugin.lua"
            local.write_text("-- local edits")
            with self.assertRaises(ValueError):
                host.prepare(profile)
            self.assertEqual(local.read_text(), "-- local edits")

    def test_desktop_authorization(self):
        opts = dict(client_id="gpc_45d0f340-9d2e-46fa-85ce-399dce43bf82", response_type="code",
                    redirect_uri=account.RETURN, state="z"*32, code_challenge="B"*43,
                    code_challenge_method="S256", resource="https://api.garrettstimpson.ca/desktop/mcp",
                    scope="mcp:use")
        base = account.ORIGIN + account.AUTHORIZE + "?"
        state = account.consent(base + urlencode(opts))
        self.assertEqual(state, opts["state"])
        self.assertEqual(account.private_login(base + urlencode(opts)), account.JOIN + "/private?" +
                         urlencode({"return_to": account.AUTHORIZE + "?" + urlencode(opts)}))
        suffix = "?state=" + state + "&code=example-value"
        issued = suffix + "&" + urlencode({"iss": account.ISSUER})
        self.assertEqual(account.callback(account.RETURN + issued, state), account.PATH + suffix)
        for bad in (suffix, issued + "&iss=x", issued + ".attack", issued + "&code=second", issued + "#extra"):
            with self.assertRaises(ValueError):
                account.callback(account.RETURN + bad, state)
        suffix = issued
        for change in ({"redirect_uri": "http://localhost:8877/"}, {"code_challenge_method": "plain"},
                       {"scope": "other"}, {"state": "invalid"}):
            with self.assertRaises(ValueError):
                account.consent(base + urlencode(opts | change))
        for reply in (account.RETURN + suffix + "&state=" + state, account.RETURN + suffix + "#fragment",
                      account.RETURN.replace("127.0.0.1", "localhost") + suffix, account.RETURN + suffix + "&next=x",
                      account.RETURN + suffix.replace(state, "q"*32)):
            with self.assertRaises(ValueError):
                account.callback(reply, state)
        for other in ("https://agent.garrettstimpson.ca.attacker.org/", "https://user@" + account.HOST,
                      "http://" + account.HOST + "/", "https://" + account.HOST + ":8443/"):
            self.assertFalse(account.account_page(other))


    def test_cloudflare_desktop_return_is_provider_bound(self):
        state = "b" * 32
        self.assertEqual(host.environment(Path("/tmp/test"))["NL_PORT"], "8787")
        args = dict(response_type="code", client_id=account.CF_CLIENT,
                    redirect_uri="http://localhost:8787/api/v1/oauth/cloudflare/callback",
                    scope="ai.read offline_access", state=state,
                    code_challenge_method="S256", code_challenge="a" * 43)
        url = account.CF_AUTHORIZE + "?"
        self.assertEqual(account.consent(url + urlencode(args)), state)
        suffix = "?state=" + state + "&code=test-value"
        self.assertEqual(account.callback(account.CF_RETURN + suffix, state, account.DASH),
                         account.CF_PATH + suffix)
        for dest, provider in ((account.RETURN, account.DASH), (account.CF_RETURN, account.HOST),
                               (account.CF_RETURN.replace("8787", "18787"), account.DASH),
                               (account.CF_RETURN, "untrusted.org")):
            with self.assertRaises(ValueError):
                account.callback(dest + suffix, state, provider)
        for key in ("redirect_uri", "client_id", "state", "code_challenge", "code_challenge_method"):
            with self.assertRaises(ValueError):
                account.consent(url + urlencode(args | {key: "bad"}))
        self.assertFalse(account.account_page(None))

    def test_sign_in_distinguishes_an_empty_page_from_a_form(self):
        for category in ("blank", "unknown", "page", "verify", "code", "notice"):
            self.assertNotIn("Use your email", account.page_message(account.HOST, 200, category))
        self.assertIn("Use your email", account.page_message(account.HOST, 200, "form"))
        self.assertIn("Local models", account.page_message(account.DASH, 200, "form"))
        for status in (400, 401, 403, 429, 503):
            self.assertNotIn("Use your email", account.page_message(account.HOST, status, "form"))
        self.assertIn("verification", account.page_message(account.HOST, 403, "verify"))
        self.assertIn("No verification", account.page_message(account.HOST, 403, "blank"))
        self.assertNotIn(".value", account.PAGE_STATE)
        self.assertNotIn("cookie", account.PAGE_STATE)

    def test_create_account_uses_default_login(self):
        self.assertEqual(account.JOIN, "https://agent.garrettstimpson.ca/login")
        self.assertIsNone(account.consent(account.JOIN))
        self.assertEqual(account.private_login(account.JOIN), account.JOIN + "/private")
        self.assertIsNone(account.private_login("https://example.org/login"))
        self.assertIsNone(account.private_login(account.JOIN + "?return_to=https://example.org"))
        self.assertIn("sign-in key only", account.page_message(account.HOST, 200, "keys"))
        self.assertIn("Discard unconfirmed", account.failure_hint(account.JOIN + "/private", 400))
        self.assertIn("eight-digit", account.failure_hint(account.ORIGIN + "/auth/email/confirm", 400))
        self.assertNotIn("eight-digit", account.failure_hint("https://example.org/auth/email/confirm", 400))

    def test_account_view_accepts_provider_styles_only_with_isolated_settings(self):
        for host in (account.HOST, account.DASH):
            rules = dict(rule.strip().split(" ", 1) for rule in
                         site_policy(True, third_party=False, account=host).split(";"))
            self.assertEqual(rules["style-src"], "'self' https://challenges.cloudflare.com 'unsafe-inline'")
            for scripts, reading, third_party in ((False, False, False), (True, True, False), (True, False, True)):
                with self.assertRaises(ValueError):
                    site_policy(scripts, reading, third_party, account=host)
        with self.assertRaises(ValueError):
            site_policy(True, third_party=False, account="example.org")

    def test_account_routes_and_frames(self):
        generation = "a" * 24
        for host_name in (account.HOST, account.DASH):
            policy = site_policy(True, third_party=False, account=host_name)
            self.assertIn("frame-src https://challenges.cloudflare.com about:;", policy)
            self.assertIn("script-src 'self' https://challenges.cloudflare.com 'unsafe-inline';", policy)
            self.assertNotIn("https:;", policy)
            self.assertIn("form-action 'self' " + account.RETURNS[host_name] + ";", policy)
            self.assertEqual("api.cloudflare.com" in policy, host_name == account.DASH)
            with patch("destinations.socket.socket") as sock:
                sock.return_value.recv.side_effect = [bytes([n]) for n in b"22222\n"]
                site_route(generation, host_name, False, account=True)
                sock.return_value.sendall.assert_called_once_with(
                    f"WEBX\n{generation} account {host_name}\n".encode())
        for host_name in ("example.org", "challenges.cloudflare.com", account.HOST + ".evil.org"):
            with self.assertRaises(ValueError):
                site_route(generation, host_name, False, account=True)
        with self.assertRaises(ValueError):
            site_route(generation, account.HOST, True, account=True)
        self.assertTrue(verification_frame("https://challenges.cloudflare.com/test"))
        for uri in ("about:blank", "about:srcdoc"):
            self.assertFalse(verification_frame(uri))
            self.assertTrue(verification_frame(uri, temporary=True))
        for uri in ("about:config", "about:blank#evil", "about:srcdoc?next", "data:text/html,sample"):
            self.assertFalse(verification_frame(uri, temporary=True))
        for uri in ("https://challenges.cloudflare.com.evil.org/", "https://challenges.cloudflare.com@evil.org/",
                    "http://challenges.cloudflare.com/", "https://challenges.cloudflare.com:444/", None):
            self.assertFalse(verification_frame(uri))


class Tools(unittest.TestCase):
    def test_reject_wrong_fields_and_types(self):
        for name, args in (("browser", dict(action="navigate")), ("desktop", dict(action="focus")),
                           ("browser", dict(action="close", tab=True)), ("browser", dict(action="new", script="x")),
                           ("neovim", dict(action="replace", file="a.py", text="x")),
                           ("neovim", dict(action="read", file="a.py", count=900)),
                           ("neovim", dict(action="open", file="a.py", text="\x1b:w")),
                           ("desktop", dict(action="shell"))):
            with self.assertRaises(ValueError):
                tools.validate(name, args)
        tools.validate("neovim", dict(action="replace", file="demo.py", first=1, count=0, revision=2,
                                       text="for i in range(3):\n\tprint(i)"))

    def test_no_access_without_socket(self):
        with patch.dict(os.environ, {}, clear=True):
            data = tools.dispatch(dict(method="tools/call", params=dict(name="browser", arguments=dict(action="tabs"))))
        self.assertTrue(data["isError"])
        self.assertEqual({t["name"] for t in tools.dispatch({"method": "tools/list"})["tools"]},
                         {"browser", "desktop", "neovim"})

    def test_local_exchange(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server:
            path = tmp + "/session"
            server.bind(path)
            server.listen(1)
            server.settimeout(3)
            recorded = []

            def serve():
                conn, _ = server.accept()
                with conn:
                    recorded.append(json.loads(conn.makefile("rb").readline(1024)))
                    conn.sendall(b'{"tabs":[]}\n')

            with patch.dict(os.environ, {"MESHTOR_GARRETT_SOCKET": path}):
                thread = threading.Thread(target=serve)
                thread.start()
                self.assertEqual(tools.exchange("browser", dict(action="tabs")), {"tabs": []})
                thread.join(4)
                self.assertEqual(recorded, [["browser", {"action": "tabs"}]])
                os.chmod(tmp, 0o755)
                with self.assertRaises(ValueError):
                    tools.exchange("browser", dict(action="tabs"))

    def test_neovim_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = editor.source(root, "check.py")
            path.write_text("# demo")
            self.assertEqual(editor.source(root, "check.py"), path)
            (root / "link.py").symlink_to(path)
            for name in ("../a", ".env", "link.py", "sub/test.py", "/absolute", "x|write", "line\n"):
                with self.assertRaises(ValueError):
                    editor.source(root, name)
            os.link(path, root / "alias.py")
            with self.assertRaises(ValueError):
                editor.source(root, "alias.py")


class BrowserGate(unittest.TestCase):
    def test_route_record_is_minimal_and_consistent(self):
        obj = Indicator()
        valid = {"web": True, "generation": "a"*24, "waiting": False}
        with patch.object(obj, "_status", return_value=valid) as request:
            self.assertEqual(obj.gate(), valid)
            request.assert_called_once_with(b'{"action":"browser-gate"}')
        for bad in ({"web": 1}, {"peers": 4}, {"waiting": True}, {"generation": "bad"}):
            with patch.object(obj, "_status", return_value=valid | bad):
                self.assertIsNone(obj.gate())

    def test_third_party_toggle(self):
        self.assertIn("script-src 'self' https:", site_policy(True))
        self.assertNotIn("https:", site_policy(True, third_party=False))
        self.assertIn("script-src 'none'", site_policy(False))
        self.assertIn("form-action 'none'", site_policy(False, reading=True))
