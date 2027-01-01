"""Exercise real binaries on loopback only. No Tor bootstrap or shared profiles."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import sealed_mail
from shelf import CHUNK, Shelf


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def start(stack, path, binary, lan):
    path.mkdir(exist_ok=True)
    assert not (path / "control").exists()
    dns = next(p for p in (port() for _ in range(64)) if 10000 <= p <= 50000 and abs(p-lan) > 2)
    env = dict(MT_LAB="tfc-local", MT_OFFLINE="1", MT_LAN_PORT=str(lan), MT_OFFSET=str(dns),
               HOME=str(path), PATH=os.defpath)
    process = subprocess.Popen([binary], cwd=path, env=env)
    stack.callback(stop, process)
    for _ in range(150):
        if (path / "control").exists():
            return path / "control"
        assert process.poll() is None, "lab daemon exited"
        time.sleep(.1)
    raise RuntimeError("lab failed to start")


def restart_mode(root, live):
    """The owner choice survives a service restart. Consent to high rates does not."""
    home = root / "restart"
    for enabled in (0, 1, 0):
        with ExitStack() as stack:
            path = start(stack, home, live, port())
            def control(cmd):
                with connect(stack, path, cmd) as sock:
                    return tuple(map(int, sock.makefile("rb").readline(64).split()))
            assert control(b"MODE\n") == (enabled, 0, 0, 0, 0)
            if enabled:
                assert control(b"TFC0\n")[0] == 0
            else:
                assert control(b"TFC1\n")[0] == 1
                assert control(b"FAST\n")[0] > 0
        path.unlink(missing_ok=True)
    print("Fresh boot, service restart, offer reset and restored Standard passed.")


def connect(stack, path, command):
    sock = stack.enter_context(socket.socket(socket.AF_UNIX))
    sock.settimeout(25)
    sock.connect(str(path))
    sock.sendall(command)
    return sock


def expect(stream, prefix):
    for _ in range(30):
        row = stream.readline(50000)
        assert row, "link ended"
        if row.startswith(prefix):
            return row.rstrip(b"\n")
    raise RuntimeError("protocol response missing")


def observe_link(stack, listener, destination):
    """Forward only our loopback fixture. Store record counts and times, never content."""
    listener.settimeout(12)
    client = stack.enter_context(listener.accept()[0])
    server = stack.enter_context(socket.create_connection(("127.0.0.1", destination), 5))
    samples = [[], []]
    errors = []
    stop_event = threading.Event()

    def pump(src, dst, slots):
        def read(n):
            data = bytearray()
            while len(data) < n:
                part = src.recv(n - len(data))
                if not part:
                    raise EOFError
                data.extend(part)
            return data

        try:
            # The dialer sends messages 1 and 3. The host sends message 2
            # and key confirmation. Only these messages use a length prefix.
            for _ in range(2):
                header = read(2)
                dst.sendall(header + read(int.from_bytes(header, "big")))
            while not stop_event.is_set():
                data = read(498)
                slots.append(time.monotonic())
                dst.sendall(data)
        except (OSError, EOFError) as error:
            if not stop_event.is_set():
                errors.append(error)

    workers = []
    for source, target, slots in [(client, server, samples[0]), (server, client, samples[1])]:
        source.settimeout(12)
        worker = threading.Thread(target=pump, args=(source, target, slots), daemon=True)
        worker.start()
        workers.append(worker)

    @stack.callback
    def finish():
        stop_event.set()
        for sock in (client, server):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for worker in workers:
            worker.join(2)
            assert not worker.is_alive()

    def check_cover():
        start = [len(events) for events in samples]
        deadline = time.monotonic() + 3
        while not all(len(events) >= n + 6 for events, n in zip(samples, start)):
            assert not errors and time.monotonic() < deadline, "missing bidirectional cover"
            time.sleep(.02)
        # Allow scheduling jitter and coalescing of adjacent TCP reads.
        for events, n in zip(samples, start):
            assert events[n + 5] - events[n] >= .30, "idle records sent in a burst"

        combined = sum(5 * 498 / (events[n + 5] - events[n]) for events, n in zip(samples, start))
        print(f"Steady link, observed bidirectional rate {combined:.0f} B/s before Tor.")

    def check_fast():
        start = [len(events) for events in samples]
        time.sleep(.65)
        for events, n in zip(samples, start):
            assert 80 <= len(events) - n <= 800, "expected fast cover even when idle"

    def check_idle(covered=()):
        time.sleep(.25)
        start = [len(events) for events in samples]
        time.sleep(1.2)
        counts = [len(events) - n for events, n in zip(samples, start)]
        assert not errors
        for index, count in enumerate(counts):
            assert (10 <= count <= 18 if index in covered else count <= 2), counts
        print(f"Idle sample (1.2 s) · {counts} records, {sum(counts) * 498} B before Tor")

    return check_cover, check_fast, check_idle


def pair(root, live, sealed):
    with ExitStack() as stack:
        lan = port()
        token = secrets.token_hex(16).encode()
        listener = stack.enter_context(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        host = start(stack, root / "host", live, lan)
        join = start(stack, root / "join", live, listener.getsockname()[1])
        for request in (b"ZONE\nweb\n", b"ZONE\nglobal@0123456789abcdef01234567\n", b"WEBX\n"):
            sock = connect(stack, host, request)
            assert sock.recv(64) == b""
        zone = connect(stack, host, b"ZONE\nclosed home.mesh\n")
        assert zone.recv(3) == b"OK\n"
        a = connect(stack, host, b"ROOM\nLOCAL " + token + b"\n")
        up = stack.enter_context(a.makefile("rb"))
        ida = expect(up, b"READY\t").split(b"\t")[1]
        b = connect(stack, join, b"ROOM\nPEER " + token + b" 127.0.0.1\n")
        check_cover, check_fast, check_idle = observe_link(stack, listener, lan)
        down = stack.enter_context(b.makefile("rb"))
        idb = expect(down, b"READY\t").split(b"\t")[1]
        expect(up, b"PEERS\t" + idb)
        expect(down, b"PEERS\t" + ida)
        def rate(path, message=b"RATE\n"):
            with connect(stack, path, message) as sock:
                return tuple(map(int, sock.makefile("rb").readline(64).split()))

        def chat(label):
            for speaker, listener, peer in [(a, down, ida), (b, up, idb)]:
                sent = time.monotonic()
                speaker.sendall(b"1\t*\tgroup traffic\n")
                assert expect(listener, b"IN\t") == b"IN\t" + peer + b"\t0\tgroup traffic"
                print(f"{label} chat delivered in {1000 * (time.monotonic() - sent):.0f} ms.")

        assert rate(host, b"MODE\n") == rate(join, b"MODE\n") == (0, 0, 0, 0, 1)
        assert rate(host, b"FAST\n") == (0, 0)
        check_idle()
        chat("Standard")

        def send(sock, dest, event):
            sock.sendall(b"1\t" + dest + b"\t" + json.dumps(event, separators=(",", ":")).encode() + b"\n")

        sender = Shelf(lambda d, e: send(a, d, e), lambda _: None)
        receiver = Shelf(lambda d, e: send(b, d, e), lambda _: None)

        def read(stream, shelf, peer):
            _, src, dm, body = expect(stream, b"IN\t").split(b"\t", 3)
            assert src == peer and dm == b"1"
            shelf.receive(peer, json.loads(body))

        def sample(path, label):
            fid = sender.publish(path, idb)
            read(down, receiver, ida)
            saved = root / (label + "-copy")
            requested = time.monotonic()
            receiver.request((ida, fid), saved)
            read(up, sender, idb)
            for _ in range(0, path.stat().st_size, CHUNK):
                read(down, receiver, ida)
            elapsed = time.monotonic() - requested
            assert saved.read_bytes() == path.read_bytes()
            print(f"{label} request through verified save in {elapsed:.3f} s, "
                  f"{saved.stat().st_size / elapsed / 1024:.1f} KiB/s logical.")

        # Same four chunks, very different amounts of information.
        repeated = root / "sample.log"
        repeated.write_bytes((b"field guide: signed reference material\n" * 3000)[:4 * CHUNK])
        unique = root / "random.dat"
        unique.write_bytes(os.urandom(4 * CHUNK))
        sample(unique, "Standard-random")
        assert rate(host, b"TFC1\n")[0] == 1
        check_idle((1,))
        assert rate(join, b"MODE\n") == (0, 0, 0, 1, 1)
        chat("Mixed")
        assert rate(join, b"TFC1\n")[0] == 1
        check_cover()
        assert rate(host) == rate(join) == (0, 0)
        assert rate(host, b"FAST\n")[0] > 0
        check_cover()
        assert rate(join) == (0, 0) and rate(host)[1] == 0
        chat("Steady")
        sample(repeated, "Steady-compressible")
        sample(unique, "Steady-random")
        check_cover()
        assert rate(join, b"FAST\n")[0] > 0
        deadline = time.monotonic() + 4
        while not (rate(host)[1] == rate(join)[1] == 1):
            assert time.monotonic() < deadline
            time.sleep(.1)
        check_fast()
        sample(unique, "Fast-random")
        fid = sender.publish(sealed, idb)
        read(down, receiver, ida)
        saved = root / "received.mtp"
        requested = time.monotonic()
        receiver.request((ida, fid), saved)
        read(up, sender, idb)
        for _ in range(3):
            read(down, receiver, ida)
        assert saved.read_bytes() == sealed.read_bytes()
        elapsed = time.monotonic() - requested
        print(f"Sealed file request through verified save in {elapsed:.3f} s, "
              f"{saved.stat().st_size / elapsed / 1024:.1f} KiB/s.")
        check_fast()
        assert rate(join, b"SLOW\n")[0] == 0
        deadline = time.monotonic() + 4
        while rate(host)[1] or rate(join)[1]:
            assert time.monotonic() < deadline
            time.sleep(.1)
        assert rate(host, b"SLOW\n")[0] == 0
        check_cover()
        print("Both directions kept cover. One offer had no effect. Either side can stop.")
        assert rate(host, b"FAST\n")[0] > 0
        for path in (host, join):
            assert rate(path, b"TFC0\n")[:2] == (0, 0)
            assert rate(path) == (0, 0)
        check_idle()
        chat("Restored Standard")
        sample(unique, "Restored-random")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("live", type=Path)
    parser.add_argument("cli", type=Path)
    args = parser.parse_args()
    live, cli = args.live.resolve(), args.cli.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        key = root / "offline.key"
        plain = root / "data"
        plain.write_bytes(os.urandom(61234))
        packet, copy = root / "packet", root / "copy.mtp"

        def run(*argv, error=False):
            result = subprocess.run([cli, "tfc", *argv], cwd=root, input=b"fixture only\n" * 2,
                                    capture_output=True, timeout=30)
            assert bool(result.returncode) == error, result.stderr
            return result.stdout

        assert run("keygen", key) == run("fingerprint", key)
        run("seal", key, plain, packet)
        run("relay", packet, copy)
        assert copy.read_bytes() == packet.read_bytes()
        frame = run("emit", copy)
        subprocess.run([cli, "tfc", "collect", root / "collected"], input=frame,
                       capture_output=True, check=True, timeout=10)
        assert (root / "collected").read_bytes() == packet.read_bytes()
        assert sealed_mail.unpack(sealed_mail.load(copy)) == packet.read_bytes()
        run("relay", key, root / "refused", error=True)
        restart_mode(root, live)
        pair(root, live, copy)
        out = root / "verified"
        run("open", key, root / "received.mtp", out)
        assert out.read_bytes() == plain.read_bytes()
        run("open", key, copy, root / "replay", error=True)
        assert not (root / "replay").exists()
        print("Default group traffic, private Files, LAN gateway refusal, Mail packet and offline handoff passed.")


if __name__ == "__main__":
    main()
