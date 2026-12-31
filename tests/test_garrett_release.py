"""Offline checks for the Garrett package included on new ISO images."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import garrett_release as release
import publish_iso


class GarrettBuild(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.enterContext(patch.dict(os.environ, {"GARRETT_ARCHIVE": ""}))

    def test_stable_tag_only(self):
        for tag, draft, pre in [("v2.10.0", True, False), ("v2.9.1", False, True),
                                ("v1.0.0-rc1", False, False), ("v1.0.0/other", False, False)]:
            response = json.dumps(dict(tag_name=tag, draft=draft, prerelease=pre))
            with self.subTest(tag=tag), patch.object(release, "fetch", return_value=response), \
                    self.assertRaises(ValueError):
                release.latest()

    def test_no_unsigned_fallback(self):
        with patch.object(release, "fetch", side_effect=subprocess.CalledProcessError(22, "curl")), \
                self.assertRaises(subprocess.CalledProcessError):
            release.prepare(self.work)
        self.assertFalse((self.work / "agent-garrett").exists())

    def test_signature_failure_prevents_extraction(self):
        with patch.object(release, "latest", return_value="v2.1.0"), \
                patch.object(release, "fetch", return_value=b"invalid"), \
                patch.object(subprocess, "run", side_effect=[None, subprocess.CalledProcessError(1, "gpgv")]) as run, \
                patch.object(tarfile, "open") as extract, self.assertRaises(subprocess.CalledProcessError):
            release.prepare(self.work)
        self.assertEqual(run.call_args.args[0][0], "gpgv")
        extract.assert_not_called()

    def test_checksum_must_be_unique_and_for_the_exact_file(self):
        name = "agent-garrett-2.1.0-linux-x86_64.tar.gz"
        line = ("c" * 64 + "  " + name + "\n").encode()
        for invalid in [line.replace(b"x86_64", b"arm64"), line * 2, line.replace(b"2.1.0", b"2.0.0")]:
            with patch.object(release, "fetch", side_effect=[invalid, b"sig"]), \
                    patch.object(subprocess, "run"), self.assertRaises(ValueError):
                release.signed_checksum(self.work, "https://example.org/", "v2.1.0", name)

    def test_stale_cache_does_not_select_an_older_release(self):
        cached = self.work / "previous.tar.gz"
        cached.write_bytes(b"previous")
        with patch.dict(os.environ, {"GARRETT_ARCHIVE": str(cached)}), \
                patch.object(release, "latest", return_value="v3.0.0"), \
                patch.object(release, "signed_checksum", return_value="f" * 64), \
                self.assertRaisesRegex(ValueError, "Stale or invalid"):
            release.prepare(self.work)
        self.assertFalse((self.work / "agent-garrett").exists())

    def test_new_version_and_finished_payload(self):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as package:
            for path in ("bin/agent-garrett", "lib/agent-garrett/garrett", "lib/agent-garrett/bin/neuron",
                         "lib/agent-garrett/LICENSE", str(release.DESKTOP)):
                entry = tarfile.TarInfo("agent-garrett/" + path)
                entry.mode = 0o755
                entry.size = 3
                package.addfile(entry, io.BytesIO(b"new"))
        digest = hashlib.sha256(archive.getvalue()).hexdigest()
        metadata = b'{"tag_name":"v3.20.15","draft":false,"prerelease":false}'
        with patch.object(release, "fetch", side_effect=[metadata, archive.getvalue()]) as fetch, \
                patch.object(release, "signed_checksum", return_value=digest):
            tag, expected, files = release.prepare(self.work)
        name = "agent-garrett-3.20.15-linux-x86_64.tar.gz"
        self.assertEqual(tag, "v3.20.15")
        self.assertTrue(fetch.call_args.args[0].endswith("/v3.20.15/" + name))
        self.assertEqual((expected / "release.sha256").read_text(), digest + "  " + name + "\n")
        actual = self.work / "candidate"
        shutil.copytree(expected, actual)
        release.compare(expected, actual, files)
        (actual / "bin/agent-garrett").write_bytes(b"old")
        with self.assertRaisesRegex(ValueError, "stale or modified"):
            release.compare(expected, actual, files)

    def test_release_during_verification_requires_rebuild(self):
        with patch.object(sys, "argv", ["garrett_release.py", "verify", "test.iso"]), \
                patch.object(release, "prepare", return_value=("v1.2.3", self.work, set())), \
                patch.object(release, "check_iso"), patch.object(release, "latest", return_value="v1.2.4"), \
                patch.object(os, "umask"), self.assertRaisesRegex(ValueError, "changed"):
            release.main()

    def test_mesh_desk_keeps_signed_files_and_rejects_changes(self):
        source, dest = self.work / "signed", self.work / "desk"
        for path in (*release.DESK_FILES, release.DESK_BINARY):
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_bytes(b"original")
        local, pin = self.work / "local", self.work / "sha"
        local.write_bytes(b"mesh build")
        pin.write_text(hashlib.sha256(local.read_bytes()).hexdigest())
        with patch.object(release, "DESK_BUILD", local), patch.object(release, "DESK_HASH", pin):
            release.install_desk(dest, source)
            release.check_desk(dest, source)
            self.assertEqual((source / release.DESK_BINARY).read_bytes(), b"original")
            for path in (*release.DESK_FILES, release.DESK_BINARY):
                data = (dest / path).read_bytes()
                (dest / path).write_bytes(b"unrecognized")
                with self.assertRaises(ValueError):
                    release.check_desk(dest, source)
                (dest / path).write_bytes(data)
            (dest / "unexpected").touch()
            with self.assertRaises(ValueError):
                release.check_desk(dest, source)
            local.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                release.install_desk(self.work / "invalid", source)

    def test_assembler_checks_finished_image_before_export(self):
        script = (ROOT / "assemble.sh").read_text()
        self.assertLess(script.index("install-garrett.sh"), script.index("mksquashfs root"))
        check = script.index('garrett_release.py" verify tools/meshtor-live.iso')
        self.assertLess(script.index("grub-mkrescue"), check)
        self.assertLess(check, script.index('install -m 0644 tools/meshtor-live.iso'))

    def test_only_verified_draft_assets_can_be_published(self):
        iso = Path("meshtor-os-2.0.3-amd64.iso")
        digest = "1" * 64
        checksum = hashlib.sha256((digest + "  " + iso.name + "\n").encode()).hexdigest()
        assets = [dict(name=iso.name, state="uploaded", digest="sha256:" + digest),
                  dict(name="SHA256SUMS", state="uploaded", digest="sha256:" + checksum)]
        draft = dict(tag_name="v2.0.3", draft=True, prerelease=False, assets=assets)
        publish_iso.validate(draft, iso, digest)
        for fields in [dict(draft=False), dict(prerelease=True), dict(tag_name="v2.0.2"),
                       dict(assets=assets[:1]), dict(assets=assets + [assets[0]]),
                       dict(assets=[dict(assets[0], digest="sha256:" + "2" * 64), assets[1]])]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                publish_iso.validate(dict(draft, **fields), iso, digest)

    def test_stale_image_never_publishes(self):
        image = self.work / "test.iso"
        image.write_bytes(b"test image")
        with patch.object(sys, "argv", ["publish_iso.py", "123", str(image)]), \
                patch.object(publish_iso, "validate"), \
                patch.object(subprocess, "check_output", return_value=b"{}") as api, \
                patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "verify")), \
                self.assertRaises(subprocess.CalledProcessError):
            publish_iso.main()
        self.assertEqual(api.call_count, 1)
        self.assertEqual(api.call_args.args[0][-1], "repos/gary23w/meshtor/releases/123")
