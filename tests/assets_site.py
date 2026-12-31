"""Disposable live Tor origin. No public listener, user input or request log."""
import hashlib
import os
from pathlib import Path
import socketserver
import struct
import zlib


def png(index):
    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", zlib.crc32(key + data))

    # Distinct solid-color swatches for WebKit snapshot checks over noisy pixels.
    color = bytes([(23, 145, 89), (192, 68, 101)][index])
    rows = b"".join(b"\0" + (color * 320 if i < 48 else
                            hashlib.shake_256(bytes([index, i])).digest(960)) for i in range(256))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 320, 256, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def fixtures(origin):
    images = [png(i) for i in range(2)]
    hashes = [hashlib.sha256(data).hexdigest() for data in images]
    token = hashlib.sha256(("\n".join(["meshtor-images-v1", origin, *hashes]) + "\n").encode()).hexdigest()
    page = ('<!doctype html><meta charset=utf-8><title>Public image trial</title>'
            '<style>body{margin:0;background:#fff;color:#000}div{width:320px;height:256px}'
            + ''.join(f'.a{i}{{background-image:var(--meshtor-png-{h},url(/tile{i}.png))}}'
                      for i, h in enumerate(hashes))
            + '</style><div class=a0></div><div class=a1></div>'
            '<h1>The two images are served from a public site for the MeshTor loading test.</h1>')
    return page.encode(), images, token


def serve():
    origin = 'http://' + Path('hs/hostname').read_text().strip()
    page, images, token = fixtures(origin)
    files = {b"/": page, b"/tile0.png": images[0], b"/tile1.png": images[1]}

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(8)
            line = self.rfile.readline(2048).split()
            if len(line) != 3 or line[0] != b'GET':
                return
            for _ in range(60):
                if self.rfile.readline(2048) == b"\r\n":
                    break
            else:
                return
            path = line[1]
            if path not in files:
                self.wfile.write(b'HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n')
                return
            doc = path == b"/"
            data = files[path]
            mime = 'text/html' if doc else 'image/png'
            marker = f'MeshTor-Images: v1={token}\r\n' if doc and not Path("decline").exists() else ''
            headers = (f'HTTP/1.0 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(data)}\r\n'
                       f'{marker}Cache-Control: public, max-age=300\r\nConnection: close\r\n\r\n')
            self.wfile.write(headers.encode() + data)

    class Server(socketserver.UnixStreamServer):
        def handle_error(self, *_):
            pass

    os.umask(0o077)
    with Server("web.sock", Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    serve()
