#!/usr/bin/env python3
"""Start one or two diskless QEMU desktops on their native X display."""
import argparse
from contextlib import contextmanager
import hashlib
import ctypes as c
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

DEFAULT_MEMORY_MIB = 2048
GAME_MEMORY_MIB = 4096


def renderer(env):
    tool = shutil.which("glxinfo") or shutil.which("glxinfo.x86_64-linux-gnu")
    if not tool:
        return b""
    try:
        result = subprocess.run([tool, "-B"], env={**env, "LC_ALL": "C"},
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return result.stdout.lower() if result.returncode == 0 else b""


def accelerated(probe):
    probe = probe.lower()
    return (b"accelerated: yes" in probe and b"direct rendering: yes" in probe and
            not any(name in probe for name in (b"llvmpipe", b"softpipe", b"swrast",
                                                b"basic render driver", b"swiftshader", b"software rasterizer",
                                                b"warp adapter")))


def graphics_probe(virgl):
    """Return the host environment and the matching GL probe, if performed."""
    env = dict(os.environ, GDK_BACKEND="x11", GSETTINGS_BACKEND="memory")
    display = env.pop("MESHTOR_HOST_DISPLAY", "").strip()
    overrides = ("GALLIUM_DRIVER", "MESA_LOADER_DRIVER_OVERRIDE", "LIBGL_ALWAYS_SOFTWARE",
                 "LIBGL_ALWAYS_INDIRECT", "DRI_PRIME")
    if (not virgl or any(key in env for key in overrides)
            or not os.access("/dev/dxg", os.R_OK | os.W_OK)
            or not Path("/usr/lib/wsl/lib/libd3d12.so").is_file()):
        return env, None
    current = renderer(env)
    if not any(name in current for name in (b"llvmpipe", b"softpipe", b"swrast")):
        return env, current
    candidate = dict(env, GALLIUM_DRIVER="d3d12")
    # The host can identify a single adapter driving the display. Verify the
    # selection before using it, otherwise let the driver choose its default.
    if display and "MESA_D3D12_DEFAULT_ADAPTER_NAME" not in env:
        selected = dict(candidate, MESA_D3D12_DEFAULT_ADAPTER_NAME=display)
        probe = renderer(selected)
        if accelerated(probe) and b"d3d12" in probe and display.encode().lower() in probe:
            return selected, probe
    probe = renderer(candidate)
    if accelerated(probe) and b"d3d12" in probe:
        return candidate, probe
    return env, current


def host_environment(virgl):
    """Keep the environment-only interface for the VM test tools."""
    return graphics_probe(virgl)[0]


def bridge_environment(env, probe):
    """Use the WSL D3D12 display route only after checking an actual EGL window."""
    if not probe or not accelerated(probe) or "LIBGL_ALWAYS_SOFTWARE" in env:
        return env
    name = next((s.partition(b":")[2].strip() for s in probe.lower().splitlines()
                 if s.startswith(b"opengl renderer string:")), b"")
    if not re.fullmatch(rb"d3d12 \([ -~]{1,180}\)", name):
        return env
    # On WSLg without DRI3, Mesa's X11 fallback is the window system used
    # by Gallium D3D12. Select it directly only for a matching hardware GPU.
    # This is a per-child experiment. Never set it on the host or in the guest.
    candidate = dict(env, GALLIUM_DRIVER="d3d12", LIBGL_ALWAYS_SOFTWARE="1")
    tool = Path(__file__).resolve().parent / "qemu" / "egl_check.py"
    try:
        result = subprocess.run([sys.executable, "-IB", str(tool)], env=candidate,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return env
    if result.returncode or result.stdout.strip().lower() != name:
        return env
    print("Host EGL draw and swap verified", flush=True)
    return candidate


def display_backend(virgl, auto):
    # Reopening the same GL context to ask the same question can serialize
    # another complete trip through the virtual graphics bridge at startup.
    env, probe = graphics_probe(virgl or auto)
    if auto:
        virgl = accelerated(renderer(env) if probe is None else probe)
    return (bridge_environment(env, probe) if virgl else env), virgl


def prime_device(vendor, drm=Path("/sys/class/drm")):
    """Return a PCI hint for a matching local Mesa render node, if present."""
    want = {"amd": "0x1002", "nvidia": "0x10de", "intel": "0x8086"}[vendor]
    for node in sorted(drm.glob("renderD[0-9]*")):
        try:
            device = (node / "device").resolve(strict=True)
            if ((device / "vendor").read_text().strip().lower() == want and
                    re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", device.name)):
                return "pci-" + re.sub(r"[:.]", "_", device.name)
        except OSError:
            continue
    return None


def gaming_backend(vendor=None):
    """Require real host acceleration for the optional game profile."""
    if vendor:
        # Never persist a device preference. A Mesa substring or PRIME hint
        # may silently choose a different adapter, so verify the renderer.
        env = dict(os.environ, GDK_BACKEND="x11", GSETTINGS_BACKEND="memory")
        env.pop("MESHTOR_HOST_DISPLAY", None)
        wsl = os.access("/dev/dxg", os.R_OK | os.W_OK)
        if wsl:
            env.update(GALLIUM_DRIVER="d3d12", MESA_D3D12_DEFAULT_ADAPTER_NAME=vendor)
        elif "DRI_PRIME" not in env:
            hint = prime_device(vendor)
            if hint:
                env["DRI_PRIME"] = hint
        probe = renderer(env)
        name = next((line.partition(b":")[2].strip() for line in probe.lower().splitlines()
                     if line.startswith(b"opengl renderer string:")), b"")
        if not accelerated(probe) or not re.search(rb"\b" + vendor.encode("ascii") + rb"\b", name):
            raise RuntimeError("The requested GPU could not be verified. Check the driver or omit --gpu-vendor.")
        if wsl:
            checked = bridge_environment(env, probe)
            if checked is env:
                raise RuntimeError("The requested GPU did not pass the WSL EGL window check.")
            return checked
        return env
    env, virgl = display_backend(False, True)
    if not virgl:
        raise RuntimeError("Gaming needs verified hardware OpenGL. Check glxinfo -B "
                           "and the host graphics driver, or launch without --gaming.")
    return env


def supports_early_fences(env):
    """Only patched builds advertise this optional virtio-vga-gl property."""
    try:
        probe = subprocess.run(["qemu-system-x86_64", "-device", "virtio-vga-gl,help"],
                               capture_output=True, env=env, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return (not probe.returncode and
            bool(re.search(rb"(?m)^\s*early-fences=<bool>", probe.stdout + probe.stderr)))


def qemu_pages(argv, base_pages):
    """Restrict page size only in the new QEMU process, including preallocation.

    Use exec so that GTK, the launcher and vCPU placement see the same PID.
    No host sysctl, reservation, root access or change to guest page policy.
    """
    if not base_pages:
        return argv
    # Linux PR_SET_THP_DISABLE and PR_GET_THP_DISABLE survive exec. Keep the
    # executable and all arguments out of the Python code, including ISO paths.
    return [sys.executable, "-IB", "-c", """
import ctypes, os, sys
prctl = ctypes.CDLL(None, use_errno=True).prctl
prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
if prctl(41, 1, 0, 0, 0) or prctl(42, 0, 0, 0, 0) != 1:
    sys.exit('Cannot set base pages for QEMU. Retry without --base-pages.')
os.execvp(sys.argv[1], sys.argv[1:])
""", *argv]


def stage_media(iso, copy, *, expected=None):
    """Copy into a private directory and verify the bytes QEMU will read."""
    # A second CD in WSL's page cache can cost more than the guest itself.
    # Advise only on our new copy, never on the source or other VMs' pages.
    def release(stream, start, end):
        if end > start and hasattr(os, "posix_fadvise"):
            try:
                os.posix_fadvise(stream.fileno(), start, end - start, os.POSIX_FADV_DONTNEED)
            except OSError:
                pass  # Cache advice is optional. Verification is mandatory.

    block_size, span = 2 << 20, 32 << 20
    sync = getattr(os, "fdatasync", os.fsync)
    checksum = hashlib.sha256()
    with iso.open("rb") as src, copy.open("xb") as dst:
        tail = 0
        while block := src.read(block_size):
            checksum.update(block)
            dst.write(block)
            if dst.tell() - tail >= span:
                dst.flush()
                sync(dst.fileno())
                release(dst, tail, dst.tell())
                tail = dst.tell()
        dst.flush()
        sync(dst.fileno())
    copy.chmod(0o400)
    checked = hashlib.sha256()
    with copy.open("rb") as verify:
        tail = 0
        while block := verify.read(block_size):
            checked.update(block)
            if verify.tell() - tail >= span:
                release(verify, tail, verify.tell())
                tail = verify.tell()
        release(verify, tail, verify.tell())
    if checked.digest() != checksum.digest() or (expected is not None and checked.hexdigest() != expected):
        raise OSError("VM media copy failed verification")


@contextmanager
def boot_media(iso, *, stage=None):
    """On WSL, replace repeated DrvFs reads with one verified local copy."""
    if stage is None:
        stage = bool(re.match(r"^/mnt/[a-zA-Z]/", str(iso)))
    if not stage:
        yield iso
        return
    # Never cache the user's home, guest RAM, writes or a persistent disk.
    with tempfile.TemporaryDirectory(prefix="meshtor-media-", dir="/tmp") as directory:
        copy = Path(directory) / "live.iso"
        stage_media(iso, copy)
        yield copy


def audio_backend(env):
    """Check the actual QEMU backend before boot. Never open a capture device."""
    server = env.get("PULSE_SERVER") or "unix:" + env.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}") + "/pulse/native"
    if not server.startswith("unix:/") or "," in server:
        return None
    backend = f"pa,id=speakers,server={server}"
    try:
        if not Path(server[5:]).is_socket():
            return None
        probe = subprocess.run(["qemu-system-x86_64", "-machine", "none", "-nodefaults",
                                "-display", "none", "-audiodev", backend, "-monitor", "stdio"],
                               input=b"quit\n", capture_output=True, timeout=3, env=env)
        if probe.returncode == 0:
            return backend
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def fit_display(env, directory):
    """Build a GTK 3 module in the private session directory, for QEMU alone."""
    source = Path(__file__).resolve().parent / "qemu" / "fit.c"
    module = Path(directory) / "meshtor-fit.so"
    try:
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "gobject-2.0"],
                                        env=env, text=True, timeout=5, stderr=subprocess.PIPE)
        subprocess.run(["cc", "-shared", "-O2", "-fPIC", str(source), "-o", str(module),
                        *shlex.split(flags), "-l:libgtk-3.so.0"], check=True, timeout=15,
                       env=env, stderr=subprocess.PIPE)
    except (OSError, subprocess.SubprocessError, ValueError):
        print("Using native QEMU sizing. Install gcc, pkg-config and libglib2.0-dev for "
              "proportional resizing with GTK 3.", file=sys.stderr, flush=True)
        return env, False
    modules = os.pathsep.join(filter(None, [env.get("GTK_MODULES"), str(module)]))
    return dict(env, GTK_MODULES=modules), True


def core_plan(allowed, count, topology=Path("/sys/devices/system/cpu")):
    """Select one allowed logical CPU per core, leaving at least two cores unpinned."""
    cores = {}
    for cpu in sorted(allowed):
        path = topology / f"cpu{cpu}" / "topology/thread_siblings_list"
        siblings = path.read_text().strip()
        if not re.fullmatch(r"\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*", siblings):
            return []
        cores.setdefault(siblings, cpu)
    if count < 1 or len(cores) < count + 2:
        return []
    return list(cores.values())[-count:]


def spread_workers(guest, count):
    """Only touch this launcher's new KVM workers. Keep GTK and I/O unconstrained."""
    originals = {}
    try:
        targets = core_plan(os.sched_getaffinity(guest.pid), count)
        if not targets or guest.poll() is not None:
            return False
        tasks = Path("/proc", str(guest.pid), "task")
        workers = {}
        for task in tasks.iterdir():
            try:
                label = (task / "comm").read_text().strip()
            except FileNotFoundError:
                continue
            match = re.fullmatch(r"CPU (\d+)/KVM", label)
            if match:
                index = int(match[1])
                if index in workers:
                    return False
                workers[index] = task
        if set(workers) != set(range(count)):
            return False
        for i, target in enumerate(targets):
            task = workers[i]
            tid = int(task.name)
            allowed = os.sched_getaffinity(tid)
            if (target not in allowed or guest.poll() is not None or
                    (task / "comm").read_text().strip() != f"CPU {i}/KVM"):
                raise OSError("KVM worker changed")
            originals[task] = allowed
            os.sched_setaffinity(tid, {target})
        return True
    except (AttributeError, OSError, ValueError):
        for task, allowed in originals.items():
            try:
                if guest.poll() is None and task.is_dir():
                    os.sched_setaffinity(int(task.name), allowed)
            except OSError:
                pass
        return False


def command(iso, number, single=False, *, virgl=False, clipboard=None, offline=False, memory_mib=DEFAULT_MEMORY_MIB,
            audio=None, early_fences=False, fit=False, spread=False):
    # Host GL presentation and guest 3D must agree. Keep the 2D backend
    # available for WSLg and other hosts where the GL bridge adds latency.
    gpu = "virtio-vga-gl,early-fences=on" if early_fences else "virtio-vga-gl"
    graphics = ["-vga", "none", "-device", gpu] if virgl else ["-vga", "virtio"]
    extra = []
    if clipboard:
        extra = ["-chardev", f"socket,id=clip,path={clipboard},server=on,wait=off",
                 "-device", "virtio-serial-pci",
                 "-device", "virtserialport,chardev=clip,name=meshtor.clipboard"]
    if audio:
        extra.extend(["-audiodev", audio, "-device", "intel-hda", "-device", "hda-output,audiodev=speakers"])
    network = ["-nic", "none"] if offline else [
        "-netdev", "user,id=mesh0", "-device",
        f"virtio-net-pci,netdev=mesh0,romfile=,mac=52:54:00:17:3c:0{number}"]
    available = os.cpu_count() or 1
    cpus = 4 if single and available >= 6 else min(available, 3)
    # The live root is a compressed, read-only CD. Demand reads during app
    # startup should not share QEMU's main event loop with GTK and keyboard
    # handling. Keep the two-machine fixtures on their original CD controller.
    media = ["-boot", "d", "-cdrom", str(iso)]
    if single:
        escaped = str(iso).replace(",", ",,")
        media = ["-object", "iothread,id=media",
                 "-device", "virtio-scsi-pci,id=scsi0,iothread=media",
                 "-drive", f"media=cdrom,format=raw,if=none,id=live,file={escaped},readonly=on",
                 "-device", "scsi-cd,drive=live,bus=scsi0.0,bootindex=1"]
        # Pay first-touch faults at boot for the small live profile only.
        # Do not lock pages or reserve several GiB for a larger desktop.
        if memory_mib <= 1024:
            media.append("-mem-prealloc")
    name = f"MeshTor OS - Live {number}"
    if single and spread:
        # Give the vCPU threads distinct names without opening a QMP socket.
        name += ",debug-threads=on"
    return ["qemu-system-x86_64", "-name", name,
            "-machine", "q35", "-enable-kvm", "-cpu", "host", "-m", str(memory_mib),
            "-smp", str(cpus), *graphics,
            "-display", f"gtk,zoom-to-fit={'on' if fit or not single else 'off'},gl={'on' if virgl else 'off'},grab-on-hover=off",
            "-device", "virtio-keyboard-pci", "-device", "virtio-tablet-pci", *media,
            *network, *extra,
            "-no-reboot", "-monitor", "none", "-serial", "none"]


def viewport(x, y, width, height, index):
    # Allow for Xwayland borders and the GTK menu. Keep both windows on
    # one monitor, even with a second screen to the right of the first.
    w = max(640, min(width // 2 - 94, (height - 175) * 8 // 5))
    h = max(505, w * 5 // 8 + 54)
    return x + index * (width // 2) + 38, y + max(0, (height - h) // 2 - 55), w, h


def window(number, pid):
    title = f"QEMU (MeshTor OS - Live {number})"
    result = subprocess.run(["xwininfo", "-name", title], text=True, capture_output=True, timeout=3)
    match = re.search(r"Window id: (0x[0-9a-fA-F]+) ", result.stdout)
    if not match:
        return None
    xid = match.group(1)
    prop = subprocess.run(["xprop", "-id", xid, "_NET_WM_PID"], capture_output=True, text=True, timeout=3)
    if prop.stdout.strip().endswith(f" = {pid}"):
        return int(xid, 16)
    return None


def arrange(pids):
    # WSLg mirrors X surfaces into Windows. Resizing the exported Windows
    # frame separately can leave stale pixels and the wrong pointer geometry.
    lib = c.CDLL("libX11.so.6")

    def function(name, result, *args):
        f = getattr(lib, name)
        f.restype = result
        f.argtypes = args
        return f

    pointer, integer = c.c_void_p, c.c_int
    display = function("XOpenDisplay", pointer, c.c_char_p)(None)
    if not display:
        raise RuntimeError("An X11 display is required")
    move = function("XMoveWindow", integer, pointer, c.c_ulong, integer, integer)
    resize = function("XMoveResizeWindow", integer, pointer, c.c_ulong, integer, integer, c.c_uint, c.c_uint)
    sync = function("XSync", integer, pointer, integer)
    try:
        monitors = subprocess.check_output(["xrandr", "--listmonitors"], text=True, timeout=3)
        screens = re.findall(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)", monitors)
        if not screens:
            raise RuntimeError("No X11 monitor")
        width, height, x, y = map(int, next((s for s in screens if s[2:] == ("+0", "+0")), screens[0]))
        remaining = dict(enumerate(pids))
        deadline = time.monotonic() + 14
        while remaining and time.monotonic() < deadline:
            for i, pid in list(remaining.items()):
                xid = window(i + 1, pid)
                if xid:
                    if len(pids) == 1:
                        # The GTK module sets its own initial size. Leave
                        # the native fallback alone during boot mode changes.
                        move(display, xid, x + max(0, (width-1280)//2),
                             y + max(0, (height-854)//2))
                    else:
                        resize(display, xid, *viewport(x, y, width, height, i))
                    sync(display, 0)
                    del remaining[i]
            time.sleep(.25)
        if remaining:
            raise RuntimeError("Cannot identify the GTK windows. Check for another live guest.")
    finally:
        function("XCloseDisplay", integer, pointer)(display)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path, nargs="?")
    parser.add_argument("--single", action="store_true", help="Open one desktop at its native size")
    parser.add_argument("--spread-vcpus", action="store_true",
                        help="Experimentally place each KVM worker on a separate core with --single")
    parser.add_argument("--base-pages", action="store_true",
                        help="Try regular Linux pages in one new QEMU process for nested KVM")
    parser.add_argument("--gpu-vendor", type=str.lower, choices=("amd", "intel", "nvidia"),
                        help="For --gaming, require a verified adapter from this vendor")
    parser.add_argument("--memory-mib", type=int,
                        help="RAM per VM in MiB (2048 normally, 4096 for gaming). Use 1024 for the 1 GiB test.")
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--gaming", action="store_true",
                         help="Start one accelerated desktop, checking GPU support and spreading KVM workers")
    backend.add_argument("--virgl", action="store_true",
                         help="Use guest VirGL and GTK GL on hosts with working 3D acceleration")
    backend.add_argument("--auto-graphics", action="store_true",
                         help="Use VirGL when the host confirms hardware GL, otherwise VirtIO 2D")
    parser.add_argument("--clipboard", action="store_true",
                        help="Show buttons for one text transfer at a time with --single")
    parser.add_argument("--offline", action="store_true", help="Test without a virtual network adapter")
    parser.add_argument("--no-audio", action="store_true", help="Start without a virtual sound card")
    parser.add_argument("--early-fences", action="store_true",
                        help="Enable VirGL notifications on a QEMU build with the early-fences property")
    parser.add_argument("--arrange", nargs=2, type=int, metavar=("PID1", "PID2"),
                        help="Position an existing pair using its Linux QEMU process IDs")
    args = parser.parse_args()
    if args.gpu_vendor and not args.gaming:
        parser.error("--gpu-vendor requires --gaming")
    if args.gaming:
        args.single = args.spread_vcpus = True
    if args.memory_mib is None:
        args.memory_mib = GAME_MEMORY_MIB if args.gaming else DEFAULT_MEMORY_MIB
    if args.memory_mib <= 0:
        parser.error("RAM per VM must be positive")
    for tool in ("xwininfo", "xprop", "xrandr"):
        if not shutil.which(tool):
            parser.error(f"Install {tool} on the host first")
    if args.arrange:
        return arrange(args.arrange)
    if args.clipboard and not args.single:
        parser.error("Use --single to share text with one VM only")
    if args.spread_vcpus and not args.single:
        parser.error("--spread-vcpus requires --single")
    if args.base_pages and not args.single:
        parser.error("--base-pages requires --single or --gaming")
    if args.clipboard:
        try:
            import tkinter
        except ImportError:
            parser.error("Install python3-tk on the host to transfer text")
    if not args.iso or not args.iso.is_file() or not os.environ.get("DISPLAY"):
        parser.error("Supply an ISO path from an X11 desktop")
    if os.geteuid() == 0 or not os.access("/dev/kvm", os.R_OK | os.W_OK):
        parser.error("Run as a normal user with KVM access")
    if args.gaming:
        try:
            env, virgl = gaming_backend(args.gpu_vendor), True
        except RuntimeError as exc:
            parser.error(str(exc))
        args.early_fences = supports_early_fences(env)
        if args.early_fences:
            env.setdefault("MESHTOR_SCANOUT_HZ", "120")
    else:
        env, virgl = display_backend(args.virgl, args.auto_graphics)
    audio = None if args.no_audio else audio_backend(env)
    print("Sound", "playback only" if audio else "no virtual sound card", flush=True)
    print("Display", "VirGL" if virgl else "VirtIO 2D", flush=True)
    with boot_media(args.iso.resolve()) as media, tempfile.TemporaryDirectory(prefix="mt-ui-", dir="/tmp") as ui:
        port = str(Path(ui) / "clipboard") if args.clipboard else None
        guest_env, fit = fit_display(env, ui) if args.single and virgl else (env, False)
        # The media and socket paths are absolute. Keep QEMU's working
        # directory off the Windows file bridge along with the staged ISO.
        guests = []
        for i in ((1,) if args.single else (1, 2)):
            argv = command(media, i, args.single, virgl=virgl, audio=audio,
                           early_fences=args.early_fences, fit=fit, spread=args.spread_vcpus,
                           clipboard=port, offline=args.offline, memory_mib=args.memory_mib)
            guests.append(subprocess.Popen(qemu_pages(argv, args.base_pages), cwd=ui, env=guest_env))
        print("Linux QEMU PIDs", *(p.pid for p in guests), flush=True)
        if port:
            tool = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor/vm_clipboard.py"
            helper = subprocess.Popen([sys.executable, "-I", tool, port], env=env)
        arrange([p.pid for p in guests])
        if args.spread_vcpus:
            argv = guests[0].args
            count = int(argv[argv.index("-smp")+1])
            applied = spread_workers(guests[0], count)
            print("vCPU placement", "separate cores" if applied else "system default", flush=True)
        for guest in guests:
            guest.wait()
        if port:
            helper.wait()


if __name__ == "__main__":
    main()
