"""Draw the desktop marks at build time. No user files or icon downloads."""
from base64 import b64encode
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from appearance import THEMES

# 24-unit pen drawings. GTK tints the symbolic version in the current state.
GLYPHS = {
    "mail": "M3 5h18v14H3Z M3 6l9 7 9-7 M3 18l6-7 M21 18l-6-7",
    "web": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3c-5 4-5 14 0 18 5-4 5-14 0-18Z",
    "chat": "M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-8l-6 4v-4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z M8 9h8 M8 13h4",
    "games": "M8 6h8c3 0 4 3 5 9s-3 5-6 1H9c-3 4-7 5-6-1S5 6 8 6Z M6 11h4 M8 9v4 M15 12h.2 M17 10h.2",
    "friends": "M12 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z M2 20c0-7 12-7 12 0 M16 5a3.5 3.5 0 0 1 0 7 M17 15q5 0 5 5",
    "files": "M3 7q0-2 2-2h5l2 2h7q2 0 2 2v8q0 2-2 2H5q-2 0-2-2Z M3 10h18",
    "tools": "M3 7h18 M3 17h18 M7 4v6 M17 14v6",
    "editor": "M5 3h10l4 4v14H5Z M14 3v5h5 M9 12h6 M9 16h4",
    "terminal": "M3 5h18v14H3Z M7 9v6 M11 15h5",
    "wifi": "M2 8a15 15 0 0 1 20 0M5 12a10 10 0 0 1 14 0M8 16a6 6 0 0 1 8 0M12 20h.1",
    "orbit": "M3 14a9 9 0 0 0 17-5M3 10a9 9 0 0 1 12-6 M12 8a4 4 0 1 0 .1 0Z M17 5a2 2 0 1 0 4 0 2 2 0 0 0-4 0Z",
    "rain": "M4 3v7m0 4v3M9 6v9m0 4v2M15 3v3m0 4v8M20 5v8m0 4v3",
    "meridian": "M2 19 10 5l5 9 3-5 4 10Z M7 11l3 2 3-2",
    "storm": "M14 2 5 14h6l-1 8 9-13h-6Z",
    "rush": "M12 2 21 20l-9-4-9 4Z M12 10v6",
    "patrol": "M12 2 21 7v7l-9 8-9-8V7Z M7 14l5-6 5 6-5-2Z",
    "book": "M12 6C9 4 5 4 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    "screen": "M3 4h18v13H3Z M12 17v3M8 20h8",
    "calc": "M5 2h14v20H5Z M8 6h8 M8 10h.3m3.6 0h.3m3.6 0h.3 M8 14h.3m3.6 0h.3m3.6 0h.3 M8 18h4m4 0h.3",
    "load": "M2 13h5l3-9 4 16 3-7h5",
    "text": "M3 5h18M3 10h14M3 15h18M3 20h10",
    "code": "M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18",
    "photo": "M3 4h18v16H3Z M3 16l5-5 4 4 3-3 6 6 M15 8h1",
    "panel": "M3 4h18v16H3Z M3 15h18 M6 17.5h1m3 0h1",
    "sound": "M3 9h4l5-5v16l-5-5H3Z M16 8q4 4 0 8 M19 5q6 7 0 14",
    "archive": "M3 4h18v5H3Z M5 9v11h14V9M10 13h4",
    "home": "M3 10 12 3l9 7v10h-7v-7h-4v7H3Z",
    "apps": "M3 3h7v7H3Z M14 3h7v7h-7Z M3 14h7v7H3Z M14 14h7v7h-7Z",
    "studio": "M3 20 11 4l8 16 M6 15h10 M11 4V2 M17 5h4 M19 3v4",
    "software": "M3 7l9-4 9 4v10l-9 4-9-4Z M3 7l9 4 9-4 M12 11v10 M8 5l9 4",
    "privacy": "M4 5l8-2 8 2v6q0 6-8 10-8-4-8-10Z M12 8v6",
    "keys": "M2 5h20v14H2Z M6 9h.1 M10 9h.1 M14 9h.1 M18 9h.1 M6 12h.1 M10 12h.1 M14 12h.1 M18 12h.1 M8 15h8",
    "settings": "M3 6h6 M13 6h8 M3 12h12 M19 12h2 M3 18h2 M9 18h12 M9 4h4v4H9Z M15 10h4v4h-4Z M5 16h4v4H5Z",
}


def glyph(path, ink, symbolic=False):
    # GTK recolours fills, including open strokes. Mask a solid rectangle
    # with the pen drawing so symbolics follow focus, contrast and selection.
    line = (f'<path d="{path}" stroke="{ink}" fill-opacity="0" stroke-width="1.75" '
            'stroke-linejoin="round" stroke-linecap="round"/>')
    if symbolic:
        line = (f'<defs><mask id="cut">{line}</mask></defs>'
                '<rect width="24" height="24" mask="url(#cut)"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">'
            + line + '</svg>')


def raster(svg, target, size):
    image = subprocess.check_output(["rsvg-convert", "-w", str(size), "-h", str(size)], input=svg.encode())
    target.write_bytes(image)


def install_folders(root):
    # Inherit stock document types and operations, replacing just the folders.
    theme = root / "usr/share/icons/Loom"
    places = theme / "scalable/places"
    places.mkdir(parents=True, exist_ok=True)
    (theme / "index.theme").write_text("""[Icon Theme]
Name=Loom
Inherits=Adwaita,hicolor
Directories=scalable/places

[scalable/places]
Size=48
Type=Scalable
MinSize=16
MaxSize=256
Context=Places
""")
    folder = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">
<path fill="#cf9bff" d="M3 9Q3 6 6 6H19L24 11H42Q45 11 45 14V37H3Z"/>
<path fill="#203937" d="M3 15H45V40H3Z"/>
<path fill="#65edb8" d="M3 20H18C25 20 25 15 32 15H45V38Q45 41 42 41H6Q3 41 3 38Z"/>
</svg>"""
    for name in ("folder", "folder-open", "inode-directory", "folder-documents", "folder-download",
                 "folder-pictures", "folder-music", "folder-videos", "user-home", "user-desktop"):
        (places / (name + ".svg")).write_text(folder)


def silhouette(ink):
    # Keep the original purple artwork. Give just the outside edge enough
    # contrast to distinguish the black fedora from a dark taskbar.
    art = b64encode((HERE / "browser/mark.png").read_bytes()).decode("ascii")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
                    width="128" height="128" viewBox="0 0 128 128">
      <defs><filter id="rim" color-interpolation-filters="sRGB">
        <feMorphology in="SourceAlpha" operator="dilate" radius="2" result="outline"/>
        <feFlood flood-color="{ink}"/><feComposite in2="outline" operator="in"/>
        <feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
      </filter></defs>
      <image x="3" y="3" width="122" height="122" filter="url(#rim)" xlink:href="data:image/png;base64,{art}"/>
    </svg>"""


def garrett_mark(ink):
    # Use the bundled mark's actual alpha without extending its outline.
    art = b64encode((HERE.parents[1] / "share/meshtor/agent-garrett.png").read_bytes()).decode("ascii")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
                    width="128" height="128" viewBox="0 0 128 128">
      <defs><filter id="coat" color-interpolation-filters="sRGB">
        <feFlood flood-color="{ink}"/><feComposite in2="SourceAlpha" operator="in"/>
      </filter></defs>
      <image x="4" y="4" width="120" height="120" filter="url(#coat)" xlink:href="data:image/png;base64,{art}"/>
    </svg>"""


def install(root):
    install_folders(root)
    icons = root / "usr/share/icons/hicolor"
    master = icons / "scalable/apps"
    master.mkdir(parents=True, exist_ok=True)
    (root / "usr/share/pixmaps").mkdir(parents=True, exist_ok=True)
    edges = {"standard": "#ce91ff", "garrett": "#e3e3e3", "ember": "#ffc482"}
    source = silhouette(edges["standard"])
    garrett = garrett_mark(edges["standard"])
    (master / "meshtor.svg").write_text(source)
    for size in (16, 24, 32, 48, 64, 128, 256):
        directory = icons / f"{size}x{size}/apps"
        directory.mkdir(parents=True, exist_ok=True)
        raster(source, directory / "meshtor.png", size)
        raster(garrett, directory / "agent-garrett.png", size)
    for name, path in GLYPHS.items():
        (master / f"loom-{name}-symbolic.svg").write_text(glyph(path, "white", symbolic=True))
    for p in THEMES.values():
        raster(silhouette(edges[p.variant]), root / p.icon.lstrip("/"), 128)
        raster(garrett_mark(edges[p.variant]), root / p.app_icon("agent-garrett").lstrip("/"), 128)
        for name in GLYPHS:
            ink = p.secondary if p.variant == "standard" and name in ("mail", "files", "editor") else p.accent
            raster(glyph(GLYPHS[name], ink), root / p.app_icon(name).lstrip("/"), 64)


if __name__ == "__main__":
    install(Path("/"))
