"""Offline WebKit video regression test for a disposable MeshTor OS guest.

Generate silent color bars with --generate DIR on a host with FFmpeg. Copy
that directory and this test into the offline guest. Run the test using
--disposable DIR. No network, account or persistent web profile is used.
"""
import argparse
import base64
import ctypes as c
import json
import os
from pathlib import Path
import subprocess
import sys

MP4 = 'video/mp4; codecs="avc1.4d401e, mp4a.40.2"'
CLIPS = (("b.webm", 'video/webm; codecs="vp8, opus"'), ("a.mp4", MP4), ("c.mp4", MP4))


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    encode = ["ffmpeg", "-nostdin", "-n", "-loglevel", "error", "-filter_threads", "1",
              "-f", "lavfi", "-i", "testsrc2=size=128x72:rate=12:duration=2",
              "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2", "-t", "2", "-threads", "1"]
    subprocess.run(encode + ["-c:v", "libx264", "-profile:v", "main", "-level", "3.0",
                            "-crf", "28", "-g", "12", "-c:a", "aac", "-movflags",
                            "+faststart", "a.mp4"], cwd=folder, check=True)
    subprocess.run(encode + ["-c:v", "libvpx", "-cpu-used", "5", "-g", "12", "-crf", "28",
                            "-b:v", "60k", "-c:a", "libopus", "b.webm"], cwd=folder, check=True)
    subprocess.run(["ffmpeg", "-nostdin", "-n", "-loglevel", "error", "-i", "a.mp4",
                    "-c", "copy", "-movflags", "empty_moov+frag_keyframe+default_base_moof",
                    "c.mp4"], cwd=folder, check=True)


HTML = """<!doctype html><video muted controls playsinline></video><script>
const clips = MEDIA, results = [], v = document.querySelector('video');
let i = 0;
document.addEventListener('keydown', event => {
    if (!event.isTrusted || event.key !== ' ' || document.title !== 'READY ' + i) return;
    event.preventDefault();
    document.title = 'PLAY ' + i;
    const [name, mime, encoded] = clips[i];
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const result = {name, canPlay: v.canPlayType(mime)};
    const pictures = new Set();
    const canvas = document.createElement('canvas');
    canvas.width = 20;
    canvas.height = 12;
    const ctx = canvas.getContext('2d', {willReadFrequently:true});
    let finished = false, url;
    const sample = setInterval(() => {
        if (v.readyState < 2 || !v.videoWidth) return;
        ctx.drawImage(v, 0, 0, 20, 12);
        let hash = 0;
        for (const n of ctx.getImageData(0, 0, 20, 12).data) hash = (Math.imul(hash, 31) + n) | 0;
        pictures.add(hash);
    }, 150);
    const timer = setTimeout(() => done('timeout'), 6000);
    function done(outcome) {
        if (finished) return;
        finished = true;
        clearInterval(sample);
        clearTimeout(timer);
        results.push({...result, outcome, ms:Math.round(v.currentTime * 1000),
                      width:v.videoWidth, pictures:pictures.size});
        v.onerror = v.onended = null;
        v.pause();
        v.removeAttribute('src');
        v.load();
        if (url) URL.revokeObjectURL(url);
        if (++i === clips.length) document.title = 'RESULT ' + JSON.stringify(results);
        else setTimeout(() => document.title = 'READY ' + i, 200);
    }
    v.onended = () => done('ended');
    v.onerror = () => done('media error ' + v.error?.code);
    try {
        if (name === 'c.mp4') {
            if (!window.MediaSource || !MediaSource.isTypeSupported(mime)) return done('unsupported MSE');
            const stream = new MediaSource();
            stream.addEventListener('sourceopen', () => {
                try {
                    const buffer = stream.addSourceBuffer(mime);
                    buffer.addEventListener('updateend', () => stream.endOfStream(), {once:true});
                    buffer.appendBuffer(bytes);
                } catch (err) { done(err.name); }
            }, {once:true});
            url = URL.createObjectURL(stream);
        } else {
            url = URL.createObjectURL(new Blob([bytes], {type:mime.split(';')[0]}));
        }
        v.src = url;
        v.play().catch(err => done(err.name));
    } catch (err) { done(err.name); }
});
document.title = 'READY 0';
</script>"""


def exercise(folder):
    if (os.getuid() != 1000 or Path("/etc/meshtor-installed").exists() or
            {p.name for p in Path("/sys/class/net").iterdir()} != {"lo"}):
        raise SystemExit("Requires a disposable, offline guest")
    if os.environ.get("DISPLAY") == ":0":
        if ("meshtor.private" not in Path("/proc/cmdline").read_text().split() or
                Path("/sys/class/dmi/id/product_name").read_text().strip() not in ("UI-1", "UI-2")):
            raise SystemExit("Requires the offline UI test guest")
    elif os.environ.get("DISPLAY") != ":194":
        raise SystemExit("Use the private Xvfb test display or the UI test guest")

    sys.path.insert(0, "/usr/local/lib/meshtor")
    from web import make_view, Gtk, GLib
    window = Gtk.Window()
    window.set_default_size(600, 400)
    view = make_view(False, "socks5://127.0.0.1:9", scripts=True, third_party=True)
    settings = view.get_settings()
    assert settings.get_media_playback_requires_user_gesture()
    assert not settings.get_enable_webrtc() and not settings.get_enable_media_stream()
    assert view.get_context().get_sandbox_enabled() and view.get_context().is_ephemeral()
    window.add(view)
    window.show_all()
    view.grab_focus()
    results = []

    def start_playback():
        # Exercise WebKit's real gesture requirement on the private X display.
        x = c.CDLL("libX11.so.6")
        xt = c.CDLL("libXtst.so.6")
        x.XOpenDisplay.restype = c.c_void_p
        d = c.c_void_p(x.XOpenDisplay(None))
        if not d:
            raise RuntimeError("Cannot open test display")
        try:
            x.XSetInputFocus(d, c.c_ulong(window.get_window().get_xid()), 1, 0)
            key = x.XKeysymToKeycode(d, 32)
            xt.XTestFakeKeyEvent(d, key, 1, 0)
            xt.XTestFakeKeyEvent(d, key, 0, 0)
            x.XSync(d, 0)
        finally:
            x.XCloseDisplay(d)
        return False

    def title_changed(*_):
        title = view.get_title() or ""
        if title.startswith("READY "):
            GLib.timeout_add(120, start_playback)
        elif title.startswith("RESULT "):
            results.extend(json.loads(title[7:]))
            Gtk.main_quit()

    data = [(name, mime, base64.b64encode((folder / name).read_bytes()).decode("ascii"))
            for name, mime in CLIPS]
    view.connect("notify::title", title_changed)
    view.connect("web-process-terminated", lambda *_: Gtk.main_quit())
    GLib.timeout_add_seconds(28, Gtk.main_quit)
    view.load_html(HTML.replace("MEDIA", json.dumps(data)), "https://example.org/")
    Gtk.main()
    print("Web playback", json.dumps(results), flush=True)
    if ([r["name"] for r in results] != [name for name, _ in CLIPS] or
            not all(r["outcome"] == "ended" and r["ms"] >= 1800 and r["width"] == 128
                    and r["pictures"] >= 5 for r in results)):
        raise SystemExit("A clip failed to decode and present changing frames")


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    action = options.add_mutually_exclusive_group(required=True)
    action.add_argument("--generate", type=Path)
    action.add_argument("--disposable", type=Path)
    args = options.parse_args()
    if args.generate:
        generate(args.generate)
    else:
        exercise(args.disposable)
