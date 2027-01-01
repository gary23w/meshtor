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
        with patch.dict(os.environ, dict(HTTPS_PROXY="http://example.org", NL_TUNNEL="1", no_proxy="*",
                                         hTTps_ProXy="direct", GARRETT_TOR_PROXY="bad", NL_BIND="0.0.0.0",
                                         MESHTOR_GARRETT_SOCKET="/tmp/untrusted", NL_GARRETT_MCP_URL="bad")):
            env = host.environment(Path("/tmp/profile"))
        for key in ("MESHTOR_GARRETT_SOCKET", "GARRETT_TOR_PROXY", "hTTps_ProXy", "NL_GARRETT_MCP_URL"):
            self.assertNotIn(key, env)
        self.assertEqual(env["NL_TUNNEL"], "0")
        self.assertEqual(env["NL_BIND"], "127.0.0.1")
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY"):
            for name in (key, key.lower()):
                self.assertEqual(env[name], "socks5h://127.0.0.1:9150")
        for key in ("NO_PROXY", "no_proxy"):
            self.assertEqual(env[key], "127.0.0.1,localhost,::1")

    def test_requires_a_regular_desktop_user_and_trusted_firewall(self):
        for uid in (0, 731, 732):
            with patch.object(os, "geteuid", return_value=uid), self.assertRaises(PermissionError):
                host.require_mesh_lock()
        with (patch.object(os, "geteuid", return_value=1000), patch.object(Path, "lstat") as inspect,
              patch.object(host.subprocess, "run") as check):
            inspect.side_effect = FileNotFoundError
            with self.assertRaises(PermissionError):
                host.require_mesh_lock()
            inspect.side_effect = None
            for owner, mode in ((1000, 0o100644), (0, 0o100664), (0, 0o100646), (0, 0o120777), (0, 0o040755)):
                inspect.return_value.st_uid, inspect.return_value.st_mode = owner, mode
                with self.assertRaises(PermissionError):
                    host.require_mesh_lock()
            check.assert_not_called()
            inspect.return_value.st_uid, inspect.return_value.st_mode = 0, 0o100644
            for failure in (OSError(), host.subprocess.CalledProcessError(3, "systemctl"),
                            host.subprocess.TimeoutExpired("systemctl", 3)):
                check.side_effect = failure
                with self.assertRaises(PermissionError):
                    host.require_mesh_lock()
            check.side_effect = None
            host.require_mesh_lock()
            self.assertEqual(check.call_args.args[0], ["/usr/bin/systemctl", "--system", "is-active",
                                                       "--quiet", "nftables.service"])
            self.assertTrue(check.call_args.kwargs["check"])
            self.assertEqual(check.call_args.kwargs["env"], {"PATH": "/usr/bin:/bin"})

    def test_cli_uses_the_installed_program_with_the_same_profile_and_proxy(self):
        from runpy import run_path
        selected = "/home/user/.local/share/meshtor/garrett/1.2.3/usr/bin/agent-garrett"
        with (
            patch.object(sys, "path", sys.path.copy()),
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, HOME=tmp),
            patch("garrett_update.program", return_value=selected),
            patch.object(os, "umask"),
            patch.object(Path, "lstat", return_value=os.stat_result((0o100644, 0, 0, 1, 0, 0, 0, 0, 0, 0))),
            patch.object(host.subprocess, "run") as check,
            patch.object(os, "geteuid", return_value=1000),
            patch.object(sys, "argv", ["garrett", "--build-version"]),
            patch.object(os, "execve", side_effect=SystemExit) as execute,
            self.assertRaises(SystemExit),
        ):
            run_path(str(LIB / "garrett_host.py"), run_name="__main__")
        check.assert_called_once()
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
        start = base + urlencode(opts)
        self.assertTrue(account.private_document(start, start))
        self.assertFalse(account.private_document(base + urlencode(opts | {"state": "t"*32}), start))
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
        self.assertIn("sign-in key", account.page_message(account.HOST, 200, "form"))
        self.assertIn("Local models", account.page_message(account.DASH, 200, "form"))
        for status in (400, 401, 403, 429, 503):
            self.assertNotIn("Use your email", account.page_message(account.HOST, status, "form"))
        self.assertIn("verification", account.page_message(account.HOST, 403, "verify"))
        self.assertIn("No verification", account.page_message(account.HOST, 403, "blank"))
        self.assertNotIn(".value", account.PAGE_STATE)
        self.assertNotIn("cookie", account.PAGE_STATE)

    def test_private_window_only_accepts_the_harness_flow(self):
        start = account.ORIGIN + account.AUTHORIZE + "?state=initial"
        self.assertIsNone(account.consent(account.JOIN))
        self.assertFalse(account.private_document(account.JOIN, account.JOIN))
        for path in ("/login/private", "/account/private"):
            self.assertTrue(account.private_document(account.ORIGIN + path + "?harness=demo", start))
        for uri in (None, account.JOIN, account.ORIGIN + "/dashboard", account.ORIGIN + "/api/dashboard",
                    account.JOIN + "/private#next", account.JOIN + "/private/", account.JOIN + "/private/../login",
                    account.JOIN + "?return_to=https://example.org", "https://example.org/login/private",
                    "https://" + account.HOST + ".example.org/account/private", account.CF_AUTHORIZE, account.RETURN):
            self.assertFalse(account.private_document(uri, start))
        self.assertIn("sign-in key only", account.page_message(account.HOST, 200, "keys"))
        self.assertIn("Discard unconfirmed", account.failure_hint(account.JOIN + "/private", 400))

    def test_account_view_locks_the_private_and_optional_provider_settings(self):
        for name in (account.HOST, account.DASH):
            scripts = name == account.DASH
            policy = site_policy(scripts, third_party=False, account=name)
            rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))
            self.assertEqual(rules["form-action"], "'self' " + account.RETURNS[name])
            self.assertNotIn("https:;", policy)
            if not scripts:
                self.assertNotIn("cloudflare.com", policy)
                self.assertEqual(rules["style-src"], "'self' 'unsafe-inline'")
                self.assertEqual(rules["img-src"], "'self' data:")
                for key in ("script-src", "worker-src", "frame-src", "connect-src", "object-src", "media-src"):
                    self.assertEqual(rules[key], "'none'")
            else:
                self.assertIn("https://api.cloudflare.com", rules["connect-src"])
                self.assertEqual(rules["frame-src"], "https://challenges.cloudflare.com about:")
                self.assertEqual(rules["style-src"], "'self' https://challenges.cloudflare.com 'unsafe-inline'")
            for bad in ((not scripts, False, False), (scripts, True, False), (scripts, False, True)):
                with self.assertRaises(ValueError):
                    site_policy(*bad, account=name)
        with self.assertRaises(ValueError):
            site_policy(True, third_party=False, account="example.org")

    def test_account_routes_and_frames(self):
        generation = "a" * 24
        for name, mode in ((account.HOST, "strict"), (account.HOST, "account"), (account.DASH, "account")):
            with patch("destinations.socket.socket") as sock:
                sock.return_value.recv.side_effect = [bytes([n]) for n in b"22222\n"]
                site_route(generation, name, False, account=mode == "account")
                sock.return_value.sendall.assert_called_once_with(
                    f"WEBX\n{generation} {mode} {name}\n".encode())
        for name in ("example.org", "challenges.cloudflare.com", account.HOST + ".evil.org"):
            with self.assertRaises(ValueError):
                site_route(generation, name, False, account=True)
        with self.assertRaises(ValueError):
            site_route(generation, account.DASH, True, account=True)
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
        self.assertIn("script-src 'self' https:", site_policy(True, third_party=True))
        self.assertNotIn("https:", site_policy(True, third_party=False))
        self.assertIn("script-src 'none'", site_policy(False))
        self.assertIn("form-action 'none'", site_policy(False, reading=True))
