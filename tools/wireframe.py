"""Bundle the installed browser UI as a self-contained, offline design preview."""
from base64 import b64encode
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "rootfs/usr/local/lib/meshtor/browser"
FONTS = ROOT / "rootfs/usr/local/share/fonts/meshtor"
sys.path.insert(0, str(UI.parent))
import appearance


def data(path, mime):
    return f"data:{mime};base64," + b64encode(path.read_bytes()).decode("ascii")


def main():
    html = (UI / "index.html").read_text()
    styles = (UI / "theme.css").read_text()
    code = (UI / "app.js").read_text()
    demo = "const themes = " + json.dumps(list(appearance.CHOICES.items())) + ";\n"
    demo += (ROOT / "tools/preview.js").read_text()
    for route, name in [("display", "ChakraPetch-Bold"), ("labels", "Rajdhani-SemiBold")]:
        styles = styles.replace(f"/{route}.ttf", data(FONTS / (name+".ttf"), "font/ttf"))
    html = html.replace("/mark.svg", data(UI / "mark.svg", "image/svg+xml"))
    html = html.replace('<link rel="stylesheet" href="/theme.css">', "<style>"+styles+"</style>")
    html = html.replace('<link rel="stylesheet" href="/bulletins.css">', "<style>"+(UI / "bulletins.css").read_text()+"</style>")
    html = html.replace('<script defer src="/bulletins.js"></script>', "")
    html = html.replace('<script defer src="/globe.js"></script>', "")
    html = html.replace('<script defer src="/collection.js"></script>', "")
    html = html.replace('<script defer src="/app.js"></script>', "")
    html = html.replace('<meta charset="utf-8">', """<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; form-action 'none'; base-uri 'none'">""")
    html = html.replace("<body>", """<body><div id="preview" class="wrap connections">
<strong>Offline preview</strong><span>Sample data only</span>
<select id="demoMode" aria-label="Preview mode">
<option value="global">Global</option><option value="private">Private only</option>
<option value="offline">Offline LAN</option></select>
<button id="palette">Switch theme</button></div>""")
    code = code[:code.index("async function api(")] + demo + code[code.index("function tag("):]
    start = code.index("  const response = await fetch")
    end = code.index(".filter(site =>", start)
    code = code[:start] + "  catalogue = " + (UI / "sites.json").read_text().strip() + code[end:]
    code = code.replace('window.open(chosen.url,"_blank","noopener,noreferrer");',
                        'warn("Preview only. No connection was made.");')
    assert "fetch(" not in code and "window.open" not in code
    scripts = "\n".join((UI / script).read_text() for script in ("globe.js", "collection.js", "bulletins.js")) + "\n" + code
    html = html.replace("</body>", "<script>"+scripts+"</script></body>")
    licenses = "\n".join((FONTS / (f+"-OFL.txt")).read_text() for f in ["chakrapetch","rajdhani"])
    out = ROOT / "out/meshtor-wireframe.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html+"\n<!--\n"+licenses+"\n-->\n", encoding="utf-8")


if __name__ == "__main__":
    main()
