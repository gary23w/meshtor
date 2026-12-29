import os
import re
import time
import base64
import hashlib
import tempfile
import shutil
import threading
import socket
import secrets
import subprocess
import statistics
from pathlib import Path
from contextlib import closing
import argparse

parser = argparse.ArgumentParser(
    description="One private network on live Tor. Run again to sample fresh circuits."
)
parser.add_argument("--live-tor", required=True, action="store_true")
parser.add_argument("binary", type=Path)
parser.add_argument("digest", help="Expected executable SHA-256")
parser.add_argument("output", type=Path)
parser.add_argument("--scenario", choices=["gallery", "mixed"], default="gallery")
parser.add_argument("--paths", type=int, choices=[1, 2], default=1)
parser.add_argument(
    "--direct",
    action="store_true",
    help="Serve the same page on the joining peer's direct neighbor.",
)
args = parser.parse_args()
if not __debug__:
    raise SystemExit("Run with Python assertions enabled")
run = args.output.resolve().parent
run.mkdir(exist_ok=True, parents=True)
name = args.output.stem
if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name) or (run / (name + ".json")).exists():
    raise SystemExit("Choose a fresh output basename")
exe_path = args.binary
digest = args.digest
mixed = args.scenario == "mixed"

start = time.monotonic()


def msg(t):
    print(f"{time.monotonic() - start:.1f}s {t}", flush=True)


with tempfile.TemporaryDirectory(prefix="m3relay-", dir="/tmp") as tmp:
    exe = Path(tmp) / "meshtor"
    exe.write_bytes(Path(exe_path).read_bytes())
    exe.chmod(0o700)
    assert hashlib.sha256(exe.read_bytes()).hexdigest() == digest
    print("Release binary", hashlib.sha256(exe.read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory(
        prefix="meshstate-",
        dir="/dev/shm" if shutil.disk_usage("/dev/shm").free > 500 * 1024**2 else tmp,
    ) as state:
        allprocs = []
        secret = base64.b32encode(secrets.token_bytes(32)).lower().strip(b"=")

        def launch(
            label,
            args,
            stdin=b"",
        ):
            d = Path(state) / label
            d.mkdir(mode=0o700, exist_ok=True)
            env = {
                k: v
                for k, v in os.environ.items()
                if k in ("PATH", "WSL_INTEROP", "WSL_DISTRO_NAME", "LANG", "TZ", "USER")
            }
            env.update(
                HOME=str(d),
                XDG_CACHE_HOME=str(d / "cache"),
                XDG_CONFIG_HOME=str(d / "config"),
                XDG_DATA_HOME=str(d / "data"),
                XDG_STATE_HOME=str(d / "state"),
                XDG_RUNTIME_DIR=str(d),
                TMPDIR=str(d),
                TOKIO_WORKER_THREADS="3",
                MESHTOR_DIAG="1",
            )
            p = subprocess.Popen(
                [exe, *args],
                cwd=d,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            p.lines = []
            p.label = label
            allprocs.append(p)
            p.stdin.write(stdin)
            p.stdin.close()

            def drain():
                for line in p.stdout:
                    if len(p.lines) < 15000:
                        p.lines.append(line.decode("utf8", "replace"))

            p.reader = threading.Thread(target=drain, daemon=True)
            p.reader.start()
            return p

        def txt(p):
            return "".join(p.lines)

        def waitfor(p, regex, timeout):
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                m = re.search(regex, txt(p))
                if m:
                    return m
                if p.poll() is not None:
                    break
                time.sleep(0.25)
            return None

        def stop(p):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            p.reader.join(timeout=2)

        def why(p):
            text = txt(p).lower()
            tags = [
                s
                for s in (
                    "could not start",
                    "could not join",
                    "no reply",
                    "key store",
                    "not ready",
                    "permission denied",
                    "address already in use",
                    "bootstrap failed",
                    "tor did not",
                    "no consensus",
                    "consensus",
                    "certificate",
                    "connection refused",
                    "connection timed out",
                    "deadline",
                    "timed out",
                    "unreachable",
                    "handshake",
                    "rendezvous",
                    "descriptor",
                    "bad password",
                    "rejected",
                    "failed to fill",
                    "authentication",
                    "onion service",
                    "connection reset",
                    "closed",
                    "eof",
                    "socks",
                    "proxy",
                    "os error",
                    "rtt measurement failed",
                    "unexpected ping response",
                    "echo length mismatch",
                    "control frames",
                    "network is unreachable",
                    "host unreachable",
                    "framing",
                    "incomplete",
                    "invalid",
                    "timeout",
                    "would block",
                )
                if s in text
            ]
            return str(p.returncode) + " " + ",".join(tags)

        browser = None
        try:
            import http.server
            import io
            import random
            from PIL import Image

            rng = random.Random(4173)
            files = {}
            for i in range(6):
                image = Image.frombytes("RGB", (136, 96), rng.randbytes(136 * 96 * 3))
                buf = io.BytesIO()
                image.save(buf, format="PNG")
                files["/img%d.png" % i] = ("image/png", buf.getvalue())
            files["/base.css"] = (
                "text/css",
                b"body{background:rgb(247,246,240);font:18px sans-serif;max-width:900px;margin:45px auto;color:#182a32}main{display:grid;gap:14px;grid-template-columns:repeat(3,1fr)}img{width:100%;border-radius:10px}article{background:#fff;padding:10px}h1{letter-spacing:-1px}",
            )
            files["/render.js"] = (
                "text/javascript",
                b"""Promise.all([fetch('/live').then(r=>r.text()),...Array.from(document.images,x=>x.decode())]).then(([text])=>{document.querySelector('#live').textContent=text;requestAnimationFrame(()=>{window.readyAt=performance.now();document.body.dataset.complete='yes'})})""",
            )
            page = (
                '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Field journal</title><link rel="icon" href="data:,"><link rel="stylesheet" href="/base.css"><script src="/render.js" defer></script></head><body><h1>Field journal</h1><p id="live">Loading</p><main>'
                + "".join(
                    '<article><img src="/img%d.png" width="136" height="96" alt="Texture %d"><h2>Sample %02d</h2></article>'
                    % (i, i, i + 1)
                    for i in range(6)
                )
                + "</main></body></html>"
            ).encode()
            hits = []
            connections = []
            bulk = rng.randbytes(128 * 1024)
            if mixed:
                for i in range(6):
                    image = Image.frombytes("RGB", (68, 48), rng.randbytes(68 * 48 * 3))
                    buf = io.BytesIO()
                    image.save(buf, format="PNG")
                    files["/mini%d.png" % i] = ("image/png", buf.getvalue())

            class Site(http.server.BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, *args):
                    pass

                def do_GET(self):
                    path = self.path
                    if path.startswith("/page/light-") and mixed:
                        mime, body = "text/html", page.replace(b"/img", b"/mini")
                    elif path == "/bulk" and mixed:
                        mime, body = "application/octet-stream", bulk
                    elif path.startswith("/page/"):
                        mime, body = "text/html", page
                    elif path == "/live":
                        mime, body = (
                            "text/plain",
                            ("Update %d" % (1 + hits.count("/live"))).encode(),
                        )
                    elif path in files:
                        mime, body = files[path]
                    else:
                        self.send_error(404)
                        return
                    if self.headers.get("Cookie") or self.headers.get("Authorization"):
                        self.send_error(403)
                        return
                    if self.headers["Host"] != "127.0.0.1:" + str(fwd):
                        self.send_error(400)
                        return
                    hits.append(path)
                    connections.append(self.client_address[1])
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header(
                        "Cache-Control",
                        "public, max-age=300" if path in files else "private, no-store",
                    )
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
            srv.daemon_threads = True
            port = srv.server_port
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            msg("Using only synthetic same-origin resources")
            sizes = {
                kind: sum(
                    len(val[1])
                    for path, val in files.items()
                    if path.startswith(("/" + prefix, "/base", "/render"))
                )
                for kind, prefix in [("gallery", "img"), ("light", "mini")]
            }

            def freeport():
                with closing(socket.socket()) as s:
                    s.bind(("127.0.0.1", 0))
                    return s.getsockname()[1]

            fwd = freeport()
            msg(
                "Fresh live Tor network, onion sharing disabled, private loopback test service."
            )
            host = launch(
                "privatehub",
                [
                    "serve",
                    "--name",
                    "meshhost",
                    "--password",
                    "-",
                    "--no-gossip",
                    *(["--allow-forward", str(port)] if args.direct else []),
                ],
                secret + b"\n",
            )
            found = waitfor(host, r"network id\s*:\s*([a-z2-7]{56}\.onion)", 146)
            if not found:
                raise RuntimeError("Host readiness: " + why(host))
            ident = found[1].encode()
            good = ident + b"\n" + secret + b"\n"
            assert secret not in txt(host).encode()
            msg("Host bootstrapped. Waiting for the temporary descriptor.")
            time.sleep(25)

            def connect(label, more, wait):
                for i in range(3):
                    p = launch(
                        label,
                        [
                            "connect",
                            "-",
                            "-",
                            "--as-node",
                            label,
                            "--race",
                            "1",
                            "--paths",
                            str(args.paths),
                            "--no-gossip",
                            "--hold",
                            "660",
                            "--tp-frames",
                            "0",
                            "--rounds",
                            "1",
                            "--settle",
                            "4",
                            *more,
                        ],
                        good,
                    )
                    if waitfor(p, wait, 100):
                        return p
                    msg(label + " not ready: " + why(p))
                    stop(p)
                    time.sleep(6)
                raise RuntimeError("failed to launch temporary peer")

            dest = (
                host
                if args.direct
                else connect(
                    "clientend",
                    ["--allow-forward", str(port)],
                    r"serving\s+: peers may reach",
                )
            )
            target = re.search(r"this node\s+:\s*(fd[0-9a-f:]+)", txt(dest))[1]
            msg("Receiver connected. Its test service is only on local loopback.")
            time.sleep(4)
            origin = connect(
                "clientstart",
                ["--web-forward", str(fwd) + ":" + target + ":" + str(port)],
                r"forward\s+: 127",
            )
            msg("Sender connected. Waiting for the route.")
            time.sleep(7)
            assert txt(host).count("peer joined:") >= (1 if args.direct else 2)
            assert "direct link up" not in txt(host)
            assert (
                "1 mesh address(es) reachable"
                if args.direct
                else "2 mesh address(es) reachable"
            ) in txt(origin) or "2 mesh address(es) reachable" in txt(dest), (
                "route did not reach sender"
            )
            import json

            js = Path(__file__).with_name("pages.cjs").read_text()
            browser = subprocess.Popen(
                [
                    os.environ.get("BENCH_NODE", "node"),
                    "-e",
                    js,
                    str(fwd),
                    args.scenario,
                ],
                cwd=Path(__file__).resolve().parent,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            rows = []
            for line in browser.stdout:
                if line.startswith("{"):
                    item = json.loads(line)
                    rows.append(item)
                    (run / (name + "-rows.json")).write_text(json.dumps(rows, indent=2))
                    msg(
                        name
                        + " "
                        + item["phase"]
                        + " "
                        + str(item["ready"])
                        + "ms, load "
                        + str(item["load"])
                        + "ms"
                    )
            if browser.wait() != 0:
                print("Synthetic page verification failed", browser.stderr.read()[:180])
                raise RuntimeError("Chrome did not finish all page loads")
            count = 6 if mixed else 7
            assert (
                len(rows) == count
                and hits.count("/live") == count
                and len([x for x in hits if x.startswith("/page/")]) == count
            )
            assert hits.count("/bulk") == (3 if mixed else 0)
            assert all(
                secret not in txt(p).encode()
                and "/base.css" not in txt(p)
                and "Field journal" not in txt(p)
                for p in allprocs
            )
            assert "direct link up" not in txt(host)
            assert len({r["fresh"] for r in rows}) == count
            stop(origin)
            if not args.direct:
                stop(dest)
            event = waitfor(host, r"(\d+) sealed packets relayed in total", 25)
            assert event and (
                int(event[1]) == 0 if args.direct else int(event[1]) > 10
            ), "unexpected relay packet count"
            stats = {
                "version": name,
                "direct": args.direct,
                "paths_requested": args.paths,
                "sha256": digest,
                "scenario": args.scenario,
                "bulk_bytes": len(bulk) * hits.count("/bulk"),
                "sizes": sizes,
                "rows": rows,
                "packets": int(event[1]) if event else None,
                "hits": len(hits),
                "private_hits": hits.count("/live"),
                "connections": len(set(connections)),
                "assets": sum(len(files[x][1]) for x in hits if x in files),
                "request_counts": [hits.count(k) for k in sorted(files)],
            }
            (run / (name + ".json")).write_text(json.dumps(stats, indent=2))
            for phase in ["light", "loaded"] if mixed else ["cold", "repeat"]:
                g = [r for r in rows if r["phase"] == phase]
                print(
                    phase,
                    {
                        k: statistics.median([r[k] for r in g])
                        for k in ("ttfb", "paint", "load", "ready")
                    },
                    [r["ready"] for r in g],
                )
            msg(
                "LIVE CHROME PASS "
                + str({k: v for k, v in stats.items() if k != "rows"})
            )
            srv.shutdown()
            srv.server_close()
        except Exception:
            for p in allprocs:
                msg(p.label + " status " + why(p))
            raise
        finally:
            if browser and browser.poll() is None:
                browser.kill()
                browser.wait()
            for p in reversed(allprocs):
                stop(p)
            msg("Temporary services stopped.")
msg("Test identities and isolated state removed.")
