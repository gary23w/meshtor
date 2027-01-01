"""Verify Steam archive routing offline. No account or Steam client required."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch, call

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import steam_source

BETA = "https://repo.steampowered.com/steam/archive/beta/steam_1.0.0.83.tar.gz"
STABLE = BETA.replace("/beta/", "/stable/")
GEN = "a" * 24
PAYLOAD = b"fixture, not a client"
GOOD = subprocess.CompletedProcess([], 0, b"200")
DENIED = subprocess.CompletedProcess([], 22, b"403")


class SteamSource(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = self.directory / "steam_1.0.0.83.tar.gz.43"
        self.gate = self.enterContext(patch.object(steam_source.Indicator, "gate"))
        self.gate.return_value = {"web": True, "generation": GEN}
        self.route = self.enterContext(patch.object(steam_source, "site_route"))
        self.owners = [Mock(), Mock()]
        self.route.side_effect = [(owner, f"socks5://127.0.0.1:{port}") for owner, port
                                  in zip(self.owners, (9201, 9202))]
        self.run = self.enterContext(patch.object(steam_source.subprocess, "run"))
        self.enterContext(patch.dict(steam_source.KNOWN, {"1.0.0.83": hashlib.sha256(PAYLOAD).hexdigest()}))

    def replies(self, *items):
        pending = iter(items)

        def run(argv, **kwargs):
            result, data = next(pending)
            Path(argv[argv.index("--output") + 1]).write_bytes(data)
            return result
        self.run.side_effect = run

    def test_fresh_origin_only_routes_on_403(self):
        self.replies((DENIED, b"denied"), (GOOD, PAYLOAD))
        with patch.dict(os.environ, {"NO_PROXY": "*", "HTTPS_PROXY": "http://example.invalid"}):
            steam_source.fetch(BETA, self.target)
        self.assertEqual(self.target.read_bytes(), PAYLOAD)
        self.assertEqual(self.route.call_args_list, [call(GEN, "repo.steampowered.com", False)] * 2)
        for record, url, port, owner in zip(self.run.call_args_list, [BETA, STABLE],
                                             [9201, 9202], self.owners):
            argv = record.args[0]
            self.assertEqual(argv[:2], ["/usr/bin/curl", "-q"])
            self.assertEqual(argv[-1], url)
            self.assertEqual(argv[argv.index("--proxy") + 1], f"socks5h://127.0.0.1:{port}")
            self.assertEqual(argv[argv.index("--noproxy") + 1], "")
            self.assertEqual(argv[argv.index("--proto") + 1], "=https")
            self.assertFalse({"--insecure", "-k", "-L", "--location"}.intersection(argv))
            self.assertEqual(set(record.kwargs["env"]), {"PATH", "LANG"})
            owner.close.assert_called_once()

    def test_same_version_only_and_no_extra_retry_after_success(self):
        self.replies((GOOD, PAYLOAD))
        steam_source.fetch(BETA, self.target)
        self.run.assert_called_once()
        self.assertEqual(self.target.read_bytes(), PAYLOAD)

    def test_no_direct_connection_or_old_generation_after_policy_change(self):
        for state in (None, {"web": False, "generation": GEN}):
            self.gate.return_value = state
            with self.assertRaises(ConnectionError):
                steam_source.fetch(BETA, self.target)
        self.route.assert_not_called()
        self.run.assert_not_called()
        self.gate.return_value = {"web": True, "generation": GEN}
        self.route.side_effect = ConnectionError()
        with self.assertRaises(ConnectionError):
            steam_source.fetch(BETA, self.target)
        self.run.assert_not_called()
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_damaged_reply_stops_before_any_extraction(self):
        self.replies((GOOD, b"unexpected bytes"))
        with self.assertRaisesRegex(ValueError, "checksum"):
            steam_source.fetch(BETA, self.target)
        self.assertEqual(list(self.directory.iterdir()), [])
        self.run.assert_called_once()

    def test_rejects_unexpected_urls(self):
        for url in [BETA.replace("https:", "http:"), BETA + "?location=example.org",
                    BETA.replace(".com/", ".com.example.org/"), BETA.replace("beta", "../beta"),
                    BETA.replace("1.0.0.83", "latest")]:
            with self.assertRaises(ValueError):
                steam_source.fetch(url, self.target)
        self.gate.assert_not_called()
        self.run.assert_not_called()

    def test_both_denied_and_timeout_leave_no_partials(self):
        self.replies((DENIED, b"1"), (DENIED, b"2"))
        with self.assertRaisesRegex(ConnectionError, "Downloads"):
            steam_source.fetch(BETA, self.target)
        self.assertEqual(list(self.directory.iterdir()), [])
        owner = Mock()
        self.route.side_effect = [(owner, "socks5://127.0.0.1:9203")]
        self.run.side_effect = subprocess.TimeoutExpired(["curl"], 365)
        with self.assertRaises(subprocess.TimeoutExpired):
            steam_source.fetch(STABLE, self.target)
        owner.close.assert_called_once()
        self.assertEqual(list(self.directory.iterdir()), [])


@unittest.skipUnless(sys.platform == "linux", "Use a local shell with a stub Steam installer")
class SteamLauncher(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        self.launch = self.home / "mesh-steam"
        self.alias = self.home / "steam"
        entry = ROOT / "rootfs/usr/local/bin"
        # No real package manager, GTK session, Steam client or network.
        self.alias.write_text((entry / "steam").read_text().replace(
            "/usr/local/bin/mesh-steam", '"$HOME/mesh-steam"'))
        script = (entry / "mesh-steam").read_text()
        for path, fixture in (("/usr/games/steam", "client"),
                              ("/usr/bin/systemctl", "service"),
                              ("/usr/local/bin/apps", "install"),
                              ("/usr/lib/i386-linux-gnu/libproxychains.so.4", "32"),
                              ("/usr/lib/x86_64-linux-gnu/libproxychains.so.4", "64"),
                              ("/usr/bin/df", "space")):
            script = script.replace(path, '"$HOME/' + fixture + '"')
        self.launch.write_text(script)
        self.launch.chmod(0o700)
        self.fixture("service", 'test "$*" = "is-active --quiet nftables.service"\n')
        self.fixture("space", 'echo "$4" > "$HOME/volume"\necho 6200000\n')

    def fixture(self, name, body):
        dest = self.home / name
        dest.write_text("#!/bin/sh\nset -eu\n" + body)
        dest.chmod(0o700)

    def invoke(self, *args):
        return subprocess.run(["/bin/sh", self.alias, *args], env=self.env, capture_output=True,
                              stdin=subprocess.DEVNULL, text=True, timeout=5)

    def test_never_forward_steam_uris_or_switches(self):
        self.fixture("mesh-steam", 'touch "$HOME/unexpected"\n')
        for arg in ("steam://run/10", "-login", "--", ""):
            self.assertEqual(self.invoke(arg).returncode, 2)
        self.assertFalse((self.home / "unexpected").exists())

    @unittest.skipIf(getattr(os, "geteuid", lambda: -1)() == 0, "Run as desktop user")
    def test_install_continues_only_after_both_architectures_are_ready(self):
        self.env["MESHTOR_STEAM_PROXYCHAINS"] = "1"
        (self.home / ".steam/root").mkdir(parents=True)
        self.fixture("client", 'printf "%s\\n" "$@" "$PROXYCHAINS_CONF_FILE" "$LD_PRELOAD" > "$HOME/args"\n')
        self.fixture("install", 'test "$*" = "--install steam"\ntouch "$HOME/64"\n')
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse((self.home / "args").exists())
        self.fixture("install", 'test "$*" = "--install steam"\ntouch "$HOME/32"\n')
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / "volume").read_text().strip(), str(self.home / ".steam/root"))
        self.assertEqual((self.home / "args").read_text().splitlines(),
                         ["-tcp", "/usr/local/lib/meshtor/steam-proxy.conf", "libproxychains.so.4"])
        (self.home / "install").unlink()
        self.assertEqual(self.invoke().returncode, 0)

    @unittest.skipIf(getattr(os, "geteuid", lambda: -1)() == 0, "Run as desktop user")
    def test_pin_desktop_proxies_without_injecting_into_games(self):
        self.env.update(HTTPS_PROXY="http://example.invalid", ALL_PROXY="",
                        http_proxy="http://example.invalid", NO_PROXY="*")
        for arch in ("32", "64"):
            (self.home / arch).touch()
        self.fixture("client", 'test "$#" = 0\n/usr/bin/env > "$HOME/env"\n')
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        env = dict(line.split("=", 1) for line in (self.home / "env").read_text().splitlines())
        for key in ("http_proxy", "HTTP_PROXY", "LD_PRELOAD", "PROXYCHAINS_CONF_FILE"):
            self.assertNotIn(key, env)
        for key, value in [("ALL_PROXY", "socks5h://127.0.0.1:9150"),
                           ("HTTPS_PROXY", "http://127.0.0.1:8118"),
                           ("NO_PROXY", "localhost,127.0.0.1,::1")]:
            self.assertEqual(env[key], value)
            self.assertEqual(env[key.lower()], value)
        self.assertEqual(env["PATH"].split(":")[0], "/usr/local/lib/meshtor/steam-source")

    @unittest.skipIf(getattr(os, "geteuid", lambda: -1)() == 0, "Run as desktop user")
    def test_firewall_inactive_before_or_after_install_stops_launch(self):
        self.fixture("service", "exit 3\n")
        self.fixture("client", 'touch "$HOME/unexpected"\n')
        self.fixture("install", 'touch "$HOME/32" "$HOME/64"\n')
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse((self.home / "32").exists())
        self.fixture("service", 'test ! -f "$HOME/32"\n')
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertTrue((self.home / "32").exists())
        self.assertFalse((self.home / "unexpected").exists())
        self.env["MESHTOR_STEAM_PROXYCHAINS"] = "1"
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse((self.home / "unexpected").exists())

    def test_bad_destination_rejected_without_network(self):
        local = self.home / "Downloads" / BETA.split("/")[-1]
        local.parent.mkdir()
        local.write_bytes(PAYLOAD)
        link = self.home / "deb-installer" / (local.name + ".12")
        link.parent.mkdir()
        link.symlink_to(local)
        for bad in (link, self.home / "arbitrary", link.parent / ".." / link.name):
            result = subprocess.run(["/bin/bash", LIB / "steam-source/curl", "-o", bad, BETA],
                                    env=self.env, capture_output=True, timeout=3)
            self.assertEqual(result.returncode, 2)
        self.assertEqual(local.read_bytes(), PAYLOAD)


if __name__ == "__main__":
    unittest.main()
