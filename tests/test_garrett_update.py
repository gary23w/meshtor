"""Offline tests for the signed, per-user upgrade and 0.6.0 setup."""
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tools"))
import garrett_update as updater
import garrett_setup as setup


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.store = self.home / "updates"
        self.bundled = self.home / "bundle"
        self.bundled.mkdir()
        (self.bundled / "release.sha256").write_text("a" * 64 + "  agent-garrett-1.1.78-linux-x86_64.tar.gz\n")
        self.enterContext(patch.multiple(updater, STORE=self.store, BUNDLED=self.bundled))
        self.enterContext(patch.object(os, "geteuid", return_value=1000))

    @staticmethod
    def staged(work, version, digest):
        tree = work / "tree"
        for name in updater.PROGRAMS:
            path = tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(version)
            path.chmod(0o700)
        (tree / ".garrett-package").write_text(digest)
        return tree

    def install(self, version):
        with patch.object(updater, "candidate", return_value=(version, "b" * 64)), \
                patch.object(updater, "stage", side_effect=self.staged):
            return updater.upgrade(lambda _: None)

    def test_activation_retry_and_rollback_protection(self):
        self.assertEqual(updater.program(), str(self.bundled / "bin/agent-garrett"))
        self.assertIn("installed", self.install("1.1.79"))
        self.assertEqual(updater.program(), str(self.store / "1.1.79" / updater.LAUNCHER))
        with patch.object(updater, "candidate", return_value=("1.1.79", "b" * 64)), \
                patch.object(updater, "stage") as stage:
            self.assertIn("up to date", updater.upgrade(lambda _: None))
            stage.assert_not_called()
        with self.assertRaises(updater.UpgradeError):
            self.install("1.1.78")
        self.assertEqual(updater.active(), "1.1.79")
        self.install("1.1.100")
        self.assertEqual(updater.active(), "1.1.100")
        self.assertTrue((self.store / "1.1.79" / updater.LAUNCHER).is_file())
        (self.store / "1.1.100" / updater.PROGRAMS[2]).unlink()
        self.assertEqual(updater.program(), str(self.bundled / "bin/agent-garrett"))

    def test_failed_check_no_partial_activation(self):
        self.install("1.1.79")
        with patch.object(updater, "candidate", return_value=("1.1.80", "a" * 64)), \
                patch.object(updater, "stage", side_effect=updater.UpgradeError("interrupted")), \
                self.assertRaises(updater.UpgradeError):
            updater.upgrade(lambda _: None)
        self.assertEqual(updater.active(), "1.1.79")
        self.assertFalse((self.store / "1.1.80").exists())
        self.assertFalse(any(p.name.startswith(".staging-") for p in self.store.iterdir()))

    def test_lock_privileges_and_invalid_version(self):
        with patch.object(os, "geteuid", return_value=0), self.assertRaises(updater.UpgradeError):
            self.install("1.1.79")
        self.assertFalse(self.store.exists())
        with self.assertRaises(updater.UpgradeError):
            self.install("../outside")
        with (self.store / "lock").open("a") as lock, self.assertRaises(updater.UpgradeError):
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.install("1.1.79")

    def test_unrelated_directory_preserved(self):
        unrelated = self.store / "1.1.79"
        unrelated.mkdir(parents=True)
        (unrelated / "notes").write_text("keep")
        with self.assertRaises(updater.UpgradeError):
            self.install("1.1.79")
        self.install("1.1.80")
        self.assertEqual((unrelated / "notes").read_text(), "keep")

    def test_signed_repository_and_proxy_only(self):
        with patch.dict(os.environ, {"https_proxy": "http://untrusted", "NO_PROXY": "*"}), \
                patch.object(subprocess, "run") as run:
            updater.apt(self.home, "apt-get", "update")
        command = run.call_args.args[0]
        self.assertIn("Acquire::https::Proxy=socks5h://127.0.0.1:9150/", command)
        self.assertIn("Acquire::http::Proxy=socks5h://127.0.0.1:9150/", command)
        self.assertIn("Dir::Etc::sourceparts=-", command)
        self.assertIn("APT::Get::AllowUnauthenticated=false", command)
        self.assertNotIn("NO_PROXY", run.call_args.kwargs["env"])
        self.assertNotIn("https_proxy", run.call_args.kwargs["env"])
        key = updater.SOURCE.read_text().split("Signed-By:\n")[1]
        key = "".join(("\n" if line == "  .\n" else line[2:]) for line in key.splitlines(True))
        self.assertEqual(hashlib.sha256(key.encode()).hexdigest(),
                         "526d046a6a3aeaa0b941f50b76fa3112274544527edeb7a701f6b1054ad435c3")

    def test_bad_package_never_extracted(self):
        package = self.home / "agent-garrett_1.1.79_amd64.deb"
        package.write_bytes(b"incomplete")
        with patch.object(updater, "apt"), patch.object(subprocess, "run") as run, \
                self.assertRaises(updater.UpgradeError):
            updater.stage(self.home, "1.1.79", "0" * 64)
        run.assert_not_called()

    def test_wrong_version_does_not_pass_launch_check(self):
        data = b"stand-in for a verified package"
        digest = hashlib.sha256(data).hexdigest()
        (self.home / "agent-garrett_1.1.79_amd64.deb").write_bytes(data)
        tree = self.staged(self.home, "1.1.79", digest)
        tree.rename(self.home / "app")
        with patch.object(updater, "apt"), patch.object(subprocess, "run") as run, \
                self.assertRaisesRegex(updater.UpgradeError, "launch check"):
            run.return_value.stdout = "1.1.78\n"
            updater.stage(self.home, "1.1.79", digest)
        self.assertEqual(run.call_args.args[0][-1], "--build-version")
        self.assertFalse((self.store / "current").exists())

    def test_legacy_setup_cannot_ship_the_new_browser_without_its_account_window(self):
        archive = self.home / "setup.zip"
        with self.assertRaisesRegex(SystemExit, "c07d38b"):
            setup.build(archive)
        self.assertFalse(archive.exists())

    def test_setup_rejects_customized_files_before_installing(self):
        archive = self.home / "setup.zip"
        with ZipFile(archive, "w") as package:
            for name in setup.FILES:
                package.writestr(name, b"fixture")
        (self.bundled / "web.py").write_text("my browser")
        (self.bundled / "garrett_host.py").write_text("my launcher")
        with self.assertRaises(SystemExit):
            setup.enable(archive, self.bundled)
        self.assertFalse((self.bundled / "garrett_update.py").exists())
        self.assertEqual((self.bundled / "web.py").read_text(), "my browser")
