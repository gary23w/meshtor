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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
import sealed_mail
from shelf import Shelf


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


def start(stack, path, binary, lan, masked):
    path.mkdir()
    dns = next(p for p in (port() for _ in range(64)) if 10000 <= p <= 50000 and abs(p-lan) > 2)
    env = dict(MT_LAB="tfc-local", MT_OFFLINE="1", MT_LAN_PORT=str(lan), MT_OFFSET=str(dns),
               HOME=str(path), PATH=os.defpath)
    if masked:
        env["MT_TFC"] = "1"
    process = subprocess.Popen([binary], cwd=path, env=env)
    stack.callback(stop, process)
    for _ in range(150):
        if (path / "control").exists():
            return path / "control"
        assert process.poll() is None, "lab daemon exited"
        time.sleep(.1)
    raise RuntimeError("lab failed to start")


def connect(stack, path, command):
    sock = stack.enter_context(socket.socket(socket.AF_UNIX))
    sock.settimeout(12)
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


def pair(root, left, right, masked, sealed):
    with ExitStack() as stack:
        lan = port()
        token = secrets.token_hex(16).encode()
        host = start(stack, root / "host", left, lan, masked)
        join = start(stack, root / "join", right, lan, masked)
        if masked:
            for request in (b"ZONE\nweb\n", b"ZONE\nglobal@0123456789abcdef01234567\n", b"WEBX\n"):
                sock = connect(stack, host, request)
                assert sock.recv(64) == b""
            zone = connect(stack, host, b"ZONE\nclosed home.mesh\n")
            assert zone.recv(3) == b"OK\n"
        a = connect(stack, host, b"ROOM\nLOCAL " + token + b"\n")
        up = stack.enter_context(a.makefile("rb"))
        ida = expect(up, b"READY\t").split(b"\t")[1]
        b = connect(stack, join, b"ROOM\nPEER " + token + b" 127.0.0.1\n")
        down = stack.enter_context(b.makefile("rb"))
        idb = expect(down, b"READY\t").split(b"\t")[1]
        expect(up, b"PEERS\t" + idb)
        expect(down, b"PEERS\t" + ida)
        for sender, receiver, peer in [(a, down, ida), (b, up, idb)]:
            sender.sendall(b"1\t*\tgroup traffic\n")
            assert expect(receiver, b"IN\t") == b"IN\t" + peer + b"\t0\tgroup traffic"
        if not masked:
            return

        def send(sock, dest, event):
            sock.sendall(b"1\t" + dest + b"\t" + json.dumps(event).encode() + b"\n")

        sender = Shelf(lambda d, e: send(a, d, e), lambda _: None)
        receiver = Shelf(lambda d, e: send(b, d, e), lambda _: None)

        def read(stream, shelf, peer):
            _, src, dm, body = expect(stream, b"IN\t").split(b"\t", 3)
            assert src == peer and dm == b"1"
            shelf.receive(peer, json.loads(body))

        fid = sender.publish(sealed, idb)
        read(down, receiver, ida)
        saved = root / "received.mtp"
        receiver.request((ida, fid), saved)
        read(up, sender, idb)
        for _ in range(3):
            read(down, receiver, ida)
        assert saved.read_bytes() == sealed.read_bytes()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("live", type=Path)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--legacy", type=Path)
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
        run("connect", "-", "-", "--socks", "127.0.0.1:0", error=True)
        pair(root, live, live, True, copy)
        out = root / "verified"
        run("open", key, root / "received.mtp", out)
        assert out.read_bytes() == plain.read_bytes()
        run("open", key, copy, root / "replay", error=True)
        assert not (root / "replay").exists()
        print("TFC group traffic, private Files, gateway refusal, Mail packet and offline handoff passed.")
        if args.legacy:
            for i, sides in enumerate([(live, args.legacy.resolve()), (args.legacy.resolve(), live)]):
                folder = root / str(i)
                folder.mkdir()
                pair(folder, *sides, False, None)
            print("Unmodified v3 and new default mode exchanged data in both host roles.")


if __name__ == "__main__":
    main()
