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
from destinations import site_policy
from workbench import Indicator


class Profile(unittest.TestCase):
    def test_no_session_until_permitted(self):
        with patch.dict(os.environ, dict(HTTPS_PROXY="http://example.org", NL_TUNNEL="1",
                                         MESHTOR_GARRETT_SOCKET="/tmp/untrusted", NL_BIND="0.0.0.0")):
            env = host.environment(Path("/tmp/profile"))
        self.assertNotIn("MESHTOR_GARRETT_SOCKET", env)
        self.assertEqual(env["NL_TUNNEL"], "0")
        self.assertEqual(env["NL_BIND"], "127.0.0.1")
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "https_proxy"):
            self.assertEqual(env[key], "socks5h://127.0.0.1:9150")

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
        self.assertIsNone(account.consent(account.JOIN))
        self.assertEqual(state, opts["state"])
        suffix = "?state=" + state + "&code=example-value"
        self.assertEqual(account.callback(account.RETURN + suffix, state), account.PATH + suffix)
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
