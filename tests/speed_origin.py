"""Synthetic public assets for disposable Tor lab hosts. No request logging."""
import hashlib
import os
from pathlib import Path
import socketserver
import subprocess

from assets_site import png

FILES = ("tile.webp", "tile.jpg", "tile.avif")
TYPES = ("png", "png", "webp", "jpeg", "avif")


def generate():
    # Encode independent test patterns, not photographs or user images.
    for i, name in enumerate(FILES):
        pixels = bytes([(240, 180, 30), (40, 120, 210), (190, 75, 230)][i])*320*48
        pixels += hashlib.shake_256(name.encode()).digest(320*208*3)
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-n", "-f", "rawvideo", "-pixel_format",
                        "rgb24", "-video_size", "320x256", "-i", "pipe:0", "-frames:v", "1", "-threads", "1",
                        "-pix_fmt", "yuvj420p" if name.endswith(".jpg") else "yuv420p", name],
                       input=pixels, check=True)


def bundle(origin):
    images = [png(i) for i in (0, 1)] + [(Path(__file__).parent / f).read_bytes() for f in FILES]
    files = images + [b".mt-banner{color:#117733;font-weight:700}"]
    hashes = [hashlib.sha256(x).hexdigest() for x in files]
    code = hashlib.sha256(("\n".join(["meshtor-assets-v2", origin, *hashes])+"\n").encode()).hexdigest()
    html = ('<!doctype html><meta charset=utf-8><title>Public assets</title><style>'
            'body{margin:0;background:white;color:black}div{width:160px;height:128px;display:inline-block;'
            'background-size:cover}h1{font-size:18px}'
            + ''.join(f'.a{i}{{background-image:var(--meshtor-{fmt}-{hashes[i]},url(/tile{i}))}}'
                      for i,fmt in enumerate(TYPES))
            + '</style><h1 class=mt-banner>All five public images support the website asset loading test.</h1>'
            + ''.join(f'<div class=a{i}></div>' for i in range(5)))
    return html.encode(), files, code


def serve():
    root = 'http://' + Path('hs/hostname').read_text().strip()
    page, images, token = bundle(root)
    files = {b"/": ("text/html", page)}
    for i, fmt in enumerate(TYPES):
        files[f'/tile{i}'.encode()] = ("image/" + fmt, images[i])

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(7)
            line = self.rfile.readline(2048).split()
            if len(line) != 3 or line[0] != b"GET":
                return
            for _ in range(60):
                if self.rfile.readline(2048) == b"\r\n":
                    break
            else:
                return
            path = line[1]
            if path not in files:
                self.wfile.write(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                return
            mime, data = files[path]
            tag = f"MeshTor-Assets: v2={token}\r\n" if path == b"/" and not Path("decline").exists() else ""
            self.wfile.write((f"HTTP/1.0 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(data)}\r\n"
                              f"{tag}Cache-Control: public, max-age=300\r\nConnection: close\r\n\r\n").encode()+data)

    class Server(socketserver.UnixStreamServer):
        def handle_error(self, *_):
            pass

    os.umask(0o077)
    with Server("web.sock", Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    import sys
    generate() if sys.argv[1:] == ["--generate"] else serve()
