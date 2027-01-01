"""Offline capability detection and display selection."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tools"))
import rendering
import live_pair
import vm_clipboard


class Rendering(unittest.TestCase):
    def test_gaming_rejects_unconfirmed_host_graphics(self):
        with patch("live_pair.display_backend", return_value=({}, False)) as backend:
            with self.assertRaisesRegex(RuntimeError, "hardware OpenGL"):
                live_pair.gaming_backend()
            backend.assert_called_once_with(False, True)
        with patch("live_pair.display_backend", return_value=({"DISPLAY": ":99"}, True)):
            self.assertEqual(live_pair.gaming_backend(), {"DISPLAY": ":99"})

    @patch.dict(os.environ, {"DISPLAY": ":99", "MESHTOR_HOST_DISPLAY": "host"}, clear=True)
    @patch("live_pair.os.access", return_value=True)
    @patch("live_pair.renderer")
    @patch("live_pair.subprocess.run")
    def test_gaming_wsl_requires_requested_vendor_and_verified_output(self, run, renderer, access):
        prefix = b"direct rendering: Yes\nAccelerated: yes\nOpenGL renderer string: "
        name = b"D3D12 (Intel Graphics)"
        renderer.return_value = prefix + name
        run.return_value = subprocess.CompletedProcess([], 0, stdout=name, stderr=b"")
        result = live_pair.gaming_backend("intel")
        self.assertEqual(result["MESA_D3D12_DEFAULT_ADAPTER_NAME"], "intel")
        self.assertNotIn("MESHTOR_HOST_DISPLAY", result)
        self.assertNotIn("MESA_D3D12_DEFAULT_ADAPTER_NAME", os.environ)
        self.assertEqual(os.environ["MESHTOR_HOST_DISPLAY"], "host")
        self.assertEqual(result["GALLIUM_DRIVER"], "d3d12")
        with self.assertRaisesRegex(RuntimeError, "could not be verified"):
            live_pair.gaming_backend("amd")
        run.return_value.stdout = b"D3D12 (Different adapter)"
        with self.assertRaisesRegex(RuntimeError, "EGL"):
            live_pair.gaming_backend("intel")
        for invalid in (b"llvmpipe (Intel)", b"notintel", b""):
            renderer.return_value = prefix + invalid + b"\nother: Intel"
            with self.assertRaisesRegex(RuntimeError, "could not be verified"):
                live_pair.gaming_backend("intel")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux render node paths")
    def test_prime_selection_uses_actual_render_node(self):
        with tempfile.TemporaryDirectory() as temp:
            drm = Path(temp)
            for n, address, vendor in ((128, "0000:01:00.0", "0x1002"),
                                       (129, "0001:0a:00.1", "0x10de"),
                                       (130, "bad", "0x8086")):
                device = drm / address
                device.mkdir()
                (device / "vendor").write_text(vendor+"\n")
                node = drm / ("renderD"+str(n))
                node.mkdir()
                (node / "device").symlink_to(device)
            self.assertEqual(live_pair.prime_device("nvidia", drm), "pci-0001_0a_00_1")
            self.assertEqual(live_pair.prime_device("amd", drm), "pci-0000_01_00_0")
            self.assertIsNone(live_pair.prime_device("intel", drm))

    @patch.dict(os.environ, {"DISPLAY": ":99"}, clear=True)
    @patch("live_pair.os.access", return_value=False)
    @patch("live_pair.prime_device", return_value="pci-0001_0a_00_1")
    @patch("live_pair.renderer", return_value=b"direct rendering: Yes\nAccelerated: yes\n"
                                             b"OpenGL renderer string: AMD Graphics")
    def test_gaming_native_prime_is_child_only_and_respects_override(self, renderer, device, access):
        self.assertEqual(live_pair.gaming_backend("amd")["DRI_PRIME"], "pci-0001_0a_00_1")
        self.assertNotIn("DRI_PRIME", os.environ)
        os.environ["DRI_PRIME"] = "1"
        self.assertEqual(live_pair.gaming_backend("amd")["DRI_PRIME"], "1")
        device.assert_called_once_with("amd")

    @patch("live_pair.subprocess.run")
    def test_probe_requires_advertised_fence_support(self, run):
        for status, output, expected in (
                (0, b"  early-fences=<bool> - on/off", True),
                (0, b"  other-early-fences=<bool>", False),
                (0, b"  edid=<bool>", False),
                (1, b"  early-fences=<bool>", False)):
            run.return_value = subprocess.CompletedProcess([], status, stdout=output, stderr=b"")
            self.assertEqual(live_pair.supports_early_fences({}), expected)
        run.side_effect = subprocess.TimeoutExpired("qemu", 3)
        self.assertFalse(live_pair.supports_early_fences({}))

    def test_base_page_command_never_interprets_media_path(self):
        unusual = "/tmp/audio 1,a 'quoted' sample.iso"
        cmd = live_pair.command(unusual, 1, single=True)
        self.assertIs(live_pair.qemu_pages(cmd, False), cmd)
        wrapped = live_pair.qemu_pages(cmd, True)
        self.assertEqual(wrapped[-len(cmd):], cmd)
        self.assertNotIn("quoted", wrapped[3])
        self.assertEqual(wrapped[0], sys.executable)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux process page settings")
    def test_base_pages_are_child_only_and_survive_exec(self):
        query = "from ctypes import CDLL; print(CDLL(None).prctl(42,0,0,0,0))"
        cmd = [sys.executable, "-IB", "-c", query]
        before = subprocess.check_output(cmd)
        self.assertEqual(subprocess.check_output(live_pair.qemu_pages(cmd, True)).strip(), b"1")
        self.assertEqual(subprocess.check_output(cmd), before)

    def test_gaming_starts_one_guest_and_preserves_explicit_memory(self):
        with tempfile.TemporaryDirectory() as work:
            iso = Path(work, "sample.iso")
            iso.write_bytes(b"launcher fixture")
            for options, expected, fences, vendor in (
                    ([], "4096", True, None),
                    (["--memory-mib", "1024", "--gpu-vendor", "AMD"], "1024", False, "amd")):
                with (patch.object(sys, "argv", ["live_pair", str(iso), "--gaming", "--no-audio", *options]),
                      patch.dict(os.environ, {"DISPLAY": ":77"}),
                      patch("live_pair.os.geteuid", return_value=1000, create=True),
                      patch("live_pair.os.access", return_value=True),
                      patch("live_pair.os.cpu_count", return_value=12),
                      patch("live_pair.shutil.which", return_value="/bin/program"),
                      patch("live_pair.gaming_backend", return_value={"DISPLAY": ":77"}) as backend,
                      patch("live_pair.supports_early_fences", return_value=fences),
                      patch("live_pair.fit_display", side_effect=lambda env, path: (env, True)),
                      patch("live_pair.subprocess.Popen") as launch,
                      patch("live_pair.arrange"),
                      patch("live_pair.spread_workers") as spread,
                      patch("live_pair.sys.stdout")):
                    launch.return_value.args = ["-smp", "4"]
                    live_pair.main()
                    backend.assert_called_once_with(vendor)
                    launch.assert_called_once()
                    argv = launch.call_args.args[0]
                    self.assertEqual(argv[argv.index("-m")+1], expected)
                    self.assertEqual("virtio-vga-gl,early-fences=on" in argv, fences)
                    self.assertEqual(launch.call_args.kwargs["env"].get("MESHTOR_SCANOUT_HZ"),
                                     "120" if fences else None)
                    spread.assert_called_once_with(launch.return_value, 4)
                    launch.return_value.wait.assert_called_once()

    def test_gaming_vendor_never_silently_ignored(self):
        with (patch.object(sys, "argv", ["live_pair", "image.iso", "--gpu-vendor", "AMD"]),
              patch("live_pair.subprocess.Popen") as launch, patch("live_pair.sys.stderr")):
            with self.assertRaises(SystemExit) as stop:
                live_pair.main()
            self.assertEqual(stop.exception.code, 2)
            launch.assert_not_called()

    @patch("live_pair.subprocess.run")
    def test_wsl_egl_requires_exact_hardware_match(self, run):
        env = {"GALLIUM_DRIVER": "d3d12", "DISPLAY": ":0"}
        probe = b"direct rendering: yes\naccelerated: yes\nopengl renderer string: "
        for gpu in (b"Adapter A", b"Other Integrated Graphics"):
            name = b"D3D12 (" + gpu + b")"
            run.return_value = subprocess.CompletedProcess([], 0, stdout=name + b"\n")
            with patch("sys.stdout"):
                candidate = live_pair.bridge_environment(env, probe + name.lower())
            self.assertEqual(candidate["GALLIUM_DRIVER"], "d3d12")
            self.assertEqual(candidate["LIBGL_ALWAYS_SOFTWARE"], "1")
            self.assertEqual(run.call_args.kwargs["env"], candidate)
            self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", env)
        for result in (b"llvmpipe", b"D3D12 (Other GPU)", b"", b"unexpected\n" + name):
            run.return_value = subprocess.CompletedProcess([], 0, stdout=result)
            self.assertIs(live_pair.bridge_environment(env, probe + name), env)
        run.side_effect = subprocess.TimeoutExpired("egl_check", 4)
        self.assertIs(live_pair.bridge_environment(env, probe + name), env)
        run.reset_mock()
        for other in (None, b"", probe + b"native", probe + b"D3D12 (Microsoft Basic Render Driver)",
                      probe + b"D3D12 (llvmpipe)", probe.replace(b"yes", b"no") + name):
            self.assertIs(live_pair.bridge_environment(env, other), env)
        manual = dict(env, LIBGL_ALWAYS_SOFTWARE="0")
        self.assertIs(live_pair.bridge_environment(manual, probe + name), manual)
        run.assert_not_called()

    @patch.dict(os.environ, {"DISPLAY": ":2"}, clear=True)
    @patch("rendering.os.access", return_value=False)
    @patch("rendering.subprocess.run")
    def test_xorg_can_supply_a_render_descriptor(self, run, access):
        info = b"direct rendering: Yes\nAccelerated: yes\nOpenGL renderer string: "
        for name, active in ((b"virgl (device)", True), (b"hardware", True),
                             (b"llvmpipe", False), (b"virgl (Microsoft Basic Render Driver)", False)):
            run.return_value = subprocess.CompletedProcess([], 0, stdout=info + name)
            self.assertEqual(rendering.session_gl(), (active, name.decode()))
        run.reset_mock()
        with patch.dict(os.environ, {"MESHTOR_SOFTWARE_RENDERING": "1"}):
            self.assertEqual(rendering.session_gl(), (False, None))
        with patch.dict(os.environ, {"DISPLAY": "remote:2"}):
            self.assertEqual(rendering.session_gl(), (False, None))
        run.assert_not_called()

    @unittest.skipUnless(hasattr(os, "posix_fadvise"), "Linux VM staging")
    def test_staging_releases_only_private_media_and_keeps_last_partial_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.iso"
            with source.open("wb") as f:
                f.seek(32 << 20)
                f.write(b"tail")
            hints = []

            def advise(fd, start, size, flag):
                self.assertFalse(os.path.samestat(os.fstat(fd), source.stat()))
                self.assertEqual(flag, os.POSIX_FADV_DONTNEED)
                hints.append((start, size))

            with patch.object(os, "posix_fadvise", advise), live_pair.boot_media(source, stage=True) as copy:
                self.assertEqual(copy.stat().st_mode & 0o777, 0o400)
                self.assertEqual(copy.stat().st_size, source.stat().st_size)
                self.assertEqual(hints, [(0, 32 << 20), (0, 32 << 20), (32 << 20, 4)])
            self.assertFalse(copy.exists())
            self.assertTrue(source.exists())

    @unittest.skipUnless(hasattr(os, "posix_fadvise"), "Linux VM staging")
    def test_media_checksum_still_required_if_cache_advice_fails(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(os, "posix_fadvise", side_effect=OSError):
            source = Path(tmp) / "source.iso"
            source.write_bytes(b"disc")
            with live_pair.boot_media(source, stage=True) as copy:
                self.assertEqual(copy.read_bytes(), b"disc")
            with self.assertRaisesRegex(OSError, "verification"):
                live_pair.stage_media(source, Path(tmp) / "bad.iso", expected="0" * 64)
            with self.assertRaises(FileExistsError):
                live_pair.stage_media(source, source)
            self.assertEqual(source.read_bytes(), b"disc")

    @patch.dict(os.environ, {}, clear=True)
    @patch("rendering.os.access", return_value=True)
    @patch("rendering.subprocess.run")
    def test_renderer_reaches_home_without_environment_or_extra_probe(self, run, access):
        run.return_value = subprocess.CompletedProcess([], 0, stdout=(
            b"direct rendering: Yes\n    Accelerated: yes\nOpenGL renderer string: virgl (adapter)\n"))
        self.assertEqual(rendering.session_gl(), (True, "virgl (adapter)"))
        run.assert_called_once()
        with patch("rendering.subprocess.Popen", side_effect=lambda args, stdin: stdin.read()) as launch:
            self.assertEqual(rendering.launch_home("virgl (adapter)"), b"virgl (adapter)\n")
            self.assertNotIn("adapter", str(launch.call_args))
        run.return_value.stdout = b"OpenGL renderer string: " + b"x" * 257
        self.assertEqual(rendering.session_gl(), (False, None))

    @patch.dict(os.environ, {"DISPLAY": ":13"}, clear=True)
    @patch("live_pair.shutil.which", return_value="/usr/bin/glxinfo")
    @patch("live_pair.Path.is_file", return_value=True)
    @patch("live_pair.os.access", return_value=True)
    @patch("live_pair.subprocess.run")
    def test_wsl_bridge_requires_verified_acceleration(self, run, access, library, tool):
        def output(text):
            return subprocess.CompletedProcess([], 0, stdout=text)
        cpu = output(b"OpenGL renderer string: llvmpipe")
        hardware = output(b"direct rendering: Yes\nAccelerated: yes\nOpenGL renderer string: D3D12 (GPU)")
        run.side_effect = [cpu, hardware]
        self.assertEqual(live_pair.host_environment(True)["GALLIUM_DRIVER"], "d3d12")
        self.assertNotIn("GALLIUM_DRIVER", os.environ)
        primary = output(hardware.stdout.replace(b"GPU", b"Test Graphics 2"))
        with patch.dict(os.environ, {"MESHTOR_HOST_DISPLAY": "Test Graphics 2"}):
            run.side_effect = [cpu, primary]
            selected = live_pair.host_environment(True)
            self.assertEqual(selected["MESA_D3D12_DEFAULT_ADAPTER_NAME"], "Test Graphics 2")
            self.assertNotIn("MESHTOR_HOST_DISPLAY", selected)
            # Ambiguous adapter names or failed probes must not force a driver.
            for mismatch in (hardware, cpu, subprocess.TimeoutExpired("glxinfo", 3)):
                run.side_effect = [cpu, mismatch, hardware]
                selected = live_pair.host_environment(True)
                self.assertEqual(selected["GALLIUM_DRIVER"], "d3d12")
                self.assertNotIn("MESA_D3D12_DEFAULT_ADAPTER_NAME", selected)
            run.side_effect = [hardware]
            self.assertNotIn("MESA_D3D12_DEFAULT_ADAPTER_NAME", live_pair.host_environment(True))
            with patch.dict(os.environ, {"MESA_D3D12_DEFAULT_ADAPTER_NAME": "Test Graphics 1"}):
                run.side_effect = [cpu, hardware]
                self.assertEqual(live_pair.host_environment(True)["MESA_D3D12_DEFAULT_ADAPTER_NAME"],
                                 "Test Graphics 1")
        for fail in (cpu, output(b"Accelerated: no\nD3D12"), subprocess.TimeoutExpired("glxinfo", 3)):
            run.side_effect = [cpu, fail]
            self.assertNotIn("GALLIUM_DRIVER", live_pair.host_environment(True))
        run.side_effect = [hardware]
        self.assertNotIn("GALLIUM_DRIVER", live_pair.host_environment(True))
        run.reset_mock()
        self.assertNotIn("GALLIUM_DRIVER", live_pair.host_environment(False))
        with patch.dict(os.environ, {"GALLIUM_DRIVER": "llvmpipe"}):
            self.assertEqual(live_pair.host_environment(True)["GALLIUM_DRIVER"], "llvmpipe")
        access.return_value = False
        self.assertNotIn("GALLIUM_DRIVER", live_pair.host_environment(True))
        run.assert_not_called()

    def test_auto_graphics_rejects_software_on_any_adapter(self):
        direct = b"direct rendering: yes\naccelerated: yes\n"
        for name in (b"llvmpipe", b"softpipe", b"swrast", b"basic render driver", b"swiftshader"):
            self.assertFalse(live_pair.accelerated(direct + name))
        self.assertTrue(live_pair.accelerated(direct + b"integrated graphics"))
        self.assertFalse(live_pair.accelerated(b""))
        self.assertFalse(live_pair.accelerated(b"direct rendering: yes\n"))

    @patch.dict(os.environ, {"DISPLAY": ":13"}, clear=True)
    @patch("live_pair.Path.is_file", return_value=True)
    @patch("live_pair.os.access", return_value=True)
    @patch("live_pair.renderer")
    def test_auto_does_not_recreate_a_probed_context(self, renderer, access, library):
        hardware = b"direct rendering: yes\naccelerated: yes\nd3d12"
        renderer.side_effect = [b"llvmpipe", hardware]
        env, enabled = live_pair.display_backend(False, True)
        self.assertTrue(enabled)
        self.assertEqual(env["GALLIUM_DRIVER"], "d3d12")
        self.assertEqual(renderer.call_count, 2)
        renderer.reset_mock()
        renderer.side_effect = [b""]
        self.assertFalse(live_pair.display_backend(False, True)[1])
        self.assertEqual(renderer.call_count, 1)
        with patch.dict(os.environ, {"DRI_PRIME": "1"}):
            renderer.side_effect = [hardware]
            self.assertTrue(live_pair.display_backend(False, True)[1])
            self.assertTrue(live_pair.display_backend(True, False)[1])
            self.assertFalse(live_pair.display_backend(False, False)[1])
            self.assertEqual(renderer.call_count, 2)

    def test_vm_does_not_exceed_available_cpus(self):
        for count, expected in ((None, 1), (1, 1), (2, 2), (4, 3), (8, 4)):
            with patch("live_pair.os.cpu_count", return_value=count):
                cmd = live_pair.command("sample.iso", 1, single=True)
                self.assertEqual(cmd[cmd.index("-smp")+1], str(expected))

    @patch.dict(os.environ, {}, clear=True)
    @patch("rendering.preferences", return_value=rendering.Preferences())
    def test_direct_windows_only_for_accelerated_virtio(self, prefs):
        for virtio in (True, False):
            for has_gl in (True, False):
                self.assertEqual(rendering.retain_windows(virtio, has_gl), not (virtio and has_gl))
        os.environ["MESHTOR_WINDOW_BACKING"] = "1"
        self.assertTrue(rendering.retain_windows(True, True))
        os.environ["MESHTOR_WINDOW_BACKING"] = "0"
        self.assertFalse(rendering.retain_windows(False, True))

    @patch.dict(os.environ, {}, clear=True)
    @patch("rendering.preferences", return_value=rendering.Preferences())
    def test_static_window_backing_respects_session_overrides(self, prefs):
        for virtio in (False, True):
            for accelerated in (False, True):
                self.assertEqual(rendering.retain_static(virtio, accelerated), virtio and accelerated)
        for choice in ("0", "1"):
            with patch.dict(os.environ, MESHTOR_WINDOW_BACKING=choice):
                self.assertFalse(rendering.retain_static(True, True))
                self.assertEqual(rendering.retain_windows(True, True), choice == "1")
        for choice in ("0", "1"):
            prefs.return_value = rendering.Preferences(backing=choice)
            self.assertFalse(rendering.retain_static(True, True))
            self.assertEqual(rendering.retain_windows(True, True), choice == "1")

    @patch("live_pair.window", side_effect=[101, 101, 102])
    @patch("live_pair.subprocess.check_output", return_value="1600/423x950/251+0+0")
    @patch("live_pair.c.CDLL")
    def test_native_window_keeps_the_boot_scale(self, library, screens, window):
        x11 = library.return_value
        x11.XOpenDisplay.return_value = 7
        live_pair.arrange([333])
        x11.XMoveWindow.assert_called_once_with(7, 101, 160, 48)
        x11.XMoveResizeWindow.assert_not_called()
        live_pair.arrange([333, 444])
        self.assertEqual(x11.XMoveResizeWindow.call_count, 2)
        x11.XMoveWindow.assert_called_once()

    def test_clipboard_is_explicit_and_uses_a_private_socket(self):
        for single in (True, False):
            self.assertNotIn("clipboard", " ".join(live_pair.command("live.iso", 1, single)))
        cmd = live_pair.command("live.iso", 1, True, clipboard="/tmp/private/test", offline=True)
        self.assertIn("socket,id=clip,path=/tmp/private/test,server=on,wait=off", cmd)
        self.assertIn("virtserialport,chardev=clip,name=" + vm_clipboard.PORT, cmd)
        self.assertNotIn("-netdev", cmd)

    def test_clipboard_accepts_only_bounded_utf8_text(self):
        for text in ("two lines\nΩ and ☕", "x" * vm_clipboard.MAX_TEXT):
            encoded = vm_clipboard.encode(text)
            self.assertEqual(encoded.count(b"\n"), 1)
            self.assertEqual(vm_clipboard.decode(encoded), text)
        for text in ("", "a\0b", "Ω" * vm_clipboard.MAX_TEXT):
            with self.assertRaises(ValueError):
                vm_clipboard.encode(text)
        for frame in (b"TEXT @@\n", b"TEXT YQ==", b"GET\n", b"TEXT /w==\n", b"TEXT AA==\n"):
            with self.assertRaises(ValueError):
                vm_clipboard.decode(frame)

    @patch.dict(os.environ, {}, clear=True)
    @patch("rendering.os.access", return_value=True)
    @patch("rendering.subprocess.run")
    def test_direct_rendering_alone_is_not_hardware(self, run, access):
        info = b"direct rendering: Yes\n   Accelerated: yes\n"
        for output, ok in ((info, True), (info + b"llvmpipe", False),
                           (info.replace(b"yes", b"no"), False),
                           (info.replace(b"Yes", b"No"), False), (b"", False)):
            run.return_value = subprocess.CompletedProcess([], 0, stdout=output)
            self.assertEqual(rendering.detect(), ok)
        run.side_effect = subprocess.TimeoutExpired("glxinfo", 2)
        self.assertFalse(rendering.detect())
        run.reset_mock()
        access.return_value = False
        self.assertFalse(rendering.detect())
        run.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    def test_fallback_is_available_per_launch(self):
        self.assertFalse(rendering.accelerated())
        os.environ["MESHTOR_ACCELERATED"] = "1"
        self.assertTrue(rendering.accelerated())
        for variable in ("MESHTOR_SOFTWARE_RENDERING", "WEBKIT_DISABLE_DMABUF_RENDERER"):
            with patch.dict(os.environ, {variable: "1"}):
                self.assertFalse(rendering.accelerated())

    def test_graphics_pair_and_default(self):
        for hardware in (False, True):
            cmd = live_pair.command("sample.iso", 1, True, virgl=hardware)
            self.assertEqual("virtio-vga-gl" in cmd, hardware)
            self.assertEqual(cmd[cmd.index("-vga")+1], "none" if hardware else "virtio")
            self.assertIn("gl=on" if hardware else "gl=off", cmd[cmd.index("-display")+1])
        self.assertNotIn("virtio-vga-gl", live_pair.command("sample.iso", 2))

    def test_fit_module_is_private_and_preserves_host_modules(self):
        env = {"GTK_MODULES": "existing"}
        with patch("live_pair.subprocess.check_output", return_value="-I/include -lgobject-2.0"), \
                patch("live_pair.subprocess.run") as compile_module:
            child, fit = live_pair.fit_display(env, "/tmp/private")
            self.assertTrue(fit)
            self.assertIn("-I/include", compile_module.call_args.args[0])
            self.assertEqual(child["GTK_MODULES"], "existing:/tmp/private/meshtor-fit.so")
            self.assertEqual(env, {"GTK_MODULES": "existing"})
        with patch("live_pair.subprocess.check_output", side_effect=FileNotFoundError()), \
                patch("live_pair.sys.stderr"):
            self.assertEqual(live_pair.fit_display(env, "/tmp/private"), (env, False))
        for single, fit, value in ((True, True, "on"), (True, False, "off"), (False, False, "on")):
            argv = live_pair.command("test.iso", 1, single=single, virgl=True, fit=fit)
            self.assertIn("zoom-to-fit=" + value, argv[argv.index("-display") + 1])

    def test_event_fences_require_an_opted_in_virgl_host(self):
        option = "virtio-vga-gl,early-fences=on"
        for virgl in (True, False):
            for enabled in (True, False):
                cmd = live_pair.command("test.iso", 1, single=True, virgl=virgl, early_fences=enabled)
                self.assertEqual(option in cmd, enabled and virgl)

    def test_guest_memory_defaults_and_override(self):
        with patch("live_pair.os.cpu_count", return_value=8):
            single = live_pair.command("sample.iso", 1, single=True)
            self.assertEqual(single[single.index("-m")+1], "2048")
            one = live_pair.command("sample.iso", 1, single=True, memory_mib=1024)
            self.assertEqual(one[one.index("-m")+1], "1024")
            self.assertEqual(one[one.index("-smp")+1], "4")
            pair = live_pair.command("sample.iso", 1)
            self.assertEqual(pair[pair.index("-m")+1], "2048")
            self.assertEqual(pair[pair.index("-smp")+1], "3")

    def test_single_desktop_reads_live_media_off_the_display_thread(self):
        one = live_pair.command("/tmp/preview,1.iso", 1, single=True, memory_mib=1024)
        self.assertIn("iothread,id=media", one)
        self.assertIn("virtio-scsi-pci,id=scsi0,iothread=media", one)
        self.assertIn("scsi-cd,drive=live,bus=scsi0.0,bootindex=1", one)
        self.assertEqual(one[one.index("-drive")+1],
                         "media=cdrom,format=raw,if=none,id=live,file=/tmp/preview,,1.iso,readonly=on")
        self.assertIn("-mem-prealloc", one)
        self.assertNotIn("-mem-prealloc", live_pair.command("sample.iso", 1, single=True))
        pair = live_pair.command("sample.iso", 2, memory_mib=1024)
        self.assertNotIn("-mem-prealloc", pair)
        self.assertEqual(pair[pair.index("-cdrom")+1], "sample.iso")

    def test_native_refresh_needs_advertised_mode(self):
        header = "DP-1 connected primary 1920x1080+0+0\n"
        self.assertIsNone(rendering.choose_mode(header + "   1920x1080  60.00*+\n   1280x720 120.00", False))
        self.assertIsNone(rendering.choose_mode(header + "   1920x1080  144.00*+ 120.00", False))
        query = header + "   1920x1080  60.00*+ 119.88 144.00"
        self.assertEqual(rendering.choose_mode(query, False), ("DP-1", "1920x1080", 119.88))
        self.assertIsNone(rendering.choose_mode(query + "\nDP-2 connected 1920x1080+1920+0", False))
        virtual = "Virtual-1 connected 720x400+0+0\n   720x400 60.00*"
        self.assertIsNone(rendering.choose_mode(virtual, False))
        self.assertEqual(rendering.choose_mode(virtual, True), ("Virtual-1", "1280x800_120", None))
        boot = virtual.replace("720x400", "1280x708")
        self.assertEqual(rendering.choose_mode(boot, True), ("Virtual-1", "1280x800_120", None))
        self.assertIsNone(rendering.choose_mode(boot, False))
        fitted = virtual.replace("720x400", "1064x800")
        self.assertEqual(rendering.choose_mode(fitted, True), ("Virtual-1", "1280x800_120", None))
        self.assertIsNone(rendering.choose_mode(fitted, False))
        self.assertIsNone(rendering.choose_mode(virtual.replace("720x400", "1440x800"), True))
        self.assertIsNone(rendering.choose_mode(virtual.replace("720x400", "1280x720"), True))

    @patch("rendering.subprocess.run")
    def test_virtual_mode_falls_back(self, run):
        def command(argv, **_):
            code = int("--mode" in argv and "1280x800_120" in argv)
            return subprocess.CompletedProcess(argv, code, stdout="Virtual-1 connected 640x480+0+0\n")
        run.side_effect = command
        rendering.configure_display(True)
        attempts = [call.args[0][-1] for call in run.call_args_list if "--mode" in call.args[0]]
        self.assertEqual(attempts, ["1280x800_120", "1280x800"])
