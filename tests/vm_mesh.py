"""Run three separate live-boot QEMU guests on real Tor, without public users.

Requires an instrumented ISO (see docs), extracted vmlinuz and initrd.img in
the working directory. Run inside a private tmpfs. Emits counts and times only.
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
import re
import secrets
import subprocess
import time


def stop(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def trial(args):
    group = secrets.token_hex(16)
    command = ["qemu-system-x86_64", "-machine", "q35", "-enable-kvm", "-cpu", "host",
               "-smp", "2", "-m", "2048", "-display", "none", "-no-reboot",
               "-device", "qemu-xhci", "-device", "usb-tablet", "-nic", "user,model=virtio-net-pci",
               "-cdrom", args.iso, "-kernel", "vmlinuz", "-initrd", "initrd.img", "-append",
               "boot=live components nopersistence noswap systemd.gpt_auto=0 noautologin "
               "nohibernate noeject quiet console=ttyS0,115200n8 console=tty0 "
               "systemd.mask=serial-getty@ttyS0.service mtlab=" + group]
    peers, received, guests = {}, {}, []
    start = time.monotonic()
    stable = None
    departed = False
    with ExitStack() as cleanup:
        while time.monotonic() - start < args.timeout:
            elapsed = time.monotonic() - start
            n = len(guests)
            # Wait for both survivors to notice the disconnect, so that
            # fresh chat must be sent over the new links.
            launch = not departed or all(peers.get(who) == 1 for who in ("guest1", "guest2"))
            if n < 3 and launch and elapsed >= [0, 0, args.late][n]:
                name = "guest" + str(4 if departed else n + 1)
                log = Path(name + ".log")
                if log.exists():
                    raise FileExistsError("Use a fresh tmpfs")
                log.touch(mode=0o600)
                vm = subprocess.Popen(command + ["-name", "meshtor-" + name,
                                                 "-serial", "file:" + str(log),
                                                 "-qmp", f"unix:{name}.sock,server=on,wait=off"])
                cleanup.callback(stop, vm)
                guests.append((name, vm, cleanup.enter_context(log.open("rb"))))
            for name, vm, f in guests:
                if vm.poll() is not None:
                    raise RuntimeError(name + " stopped")
                while True:
                    at = f.tell()
                    line = f.readline()
                    if not line.endswith(b"\n"):
                        f.seek(at)
                        break
                    found = re.search(rb"MTQA ([\d.]+) (boot|ready|peers|received|reset) (\d+)", line)
                    if found:
                        when, kind, value = found[1].decode(), found[2].decode(), int(found[3])
                        print(round(elapsed, 1), name, when, kind, value, flush=True)
                        if kind in ("reset", "ready", "peers"):
                            peers[name] = value
                        if kind in ("reset", "ready", "received"):
                            received[name] = value
            complete = all(peers.get(name) == 2 and received.get(name) ==
                           (3 if departed and name != "guest4" else 2) for name, _, _ in guests)
            if len(guests) == 3 and complete:
                stable = elapsed if stable is None else stable
                if elapsed - stable >= args.hold:
                    print(f"All links and messages at {stable:.1f}s. Stable for {args.hold}s.", flush=True)
                    if not args.replace or departed:
                        return
                    name, vm, log = guests.pop()
                    stop(vm)
                    log.close()
                    del peers[name], received[name]
                    stable = None
                    departed = True
                    print(round(elapsed, 1), "third guest stopped", flush=True)
            else:
                stable = None
            time.sleep(.2)
        raise SystemExit("Incomplete mesh or missing messages at deadline")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso")
    parser.add_argument("--late", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--hold", type=int, default=15)
    parser.add_argument("--replace", action="store_true",
                        help="Stop the third VM and require a fresh replacement to join")
    trial(parser.parse_args())
