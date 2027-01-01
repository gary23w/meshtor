"""Bundle the installed browser UI as a self-contained, offline design preview."""
from base64 import b64encode
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "rootfs/usr/local/lib/meshtor/browser"
FONTS = ROOT / "rootfs/usr/local/share/fonts/meshtor"
sys.path.insert(0, str(UI.parent))
import appearance
import studio
import stacks
from build_stack import compile_design


def data(path, mime):
    return f"data:{mime};base64," + b64encode(path.read_bytes()).decode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--designs", type=Path, help="Preview a compiled designs.json")
    args = parser.parse_args()
    html = (UI / "index.html").read_text()
    styles = (UI / "theme.css").read_text()
    code = (UI / "app.js").read_text()
    demo = "const themes = " + json.dumps(list(appearance.CHOICES.items())) + ";\n"
    if args.designs:
        packed = stacks.catalog_file(args.designs)
        if not packed:
            parser.error("Expected a compiled design catalog.")
    else:
        examples = [compile_design(ROOT / "profiles" / name) for name in ("harbour", "press")]
        packed = {stacks.identifier(p): p for p in examples}
    demo += "const designs = " + json.dumps(packed).replace("<", "\\u003c") + ";\n"
    demo += (ROOT / "tools/preview.js").read_text()
    for route, name in [("display", "ChakraPetch-Bold"), ("labels", "Rajdhani-SemiBold")]:
        styles = styles.replace(f"/{route}.ttf", data(FONTS / (name+".ttf"), "font/ttf"))
    html = html.replace("/mark.png", data(UI / "mark.png", "image/png"))
    html = html.replace('<link rel="stylesheet" href="/theme.css">', "<style>"+styles+"</style>")
    html = html.replace('<link rel="stylesheet" href="/bulletins.css">', "<style>"+(UI / "bulletins.css").read_text()+"</style>")
    html = html.replace('<link rel="stylesheet" href="/studio.css">', "<style>"+(UI / "studio.css").read_text()+"</style>")
    html = html.replace('<script defer src="/studio.js"></script>', "")
    html = html.replace('<link rel="stylesheet" href="/workshop.css">', "<style>"+(UI / "workshop.css").read_text()+"</style>")
    html = html.replace('<script defer src="/workshop.js"></script>', "")
    html = html.replace('<script defer src="/bulletins.js"></script>', "")
    html = html.replace('<script defer src="/collection.js"></script>', "")
    html = html.replace('<script defer src="/app.js"></script>', "")
    html = html.replace('<meta charset="utf-8">', """<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; form-action 'none'; base-uri 'none'">""")
    html = html.replace("<body>", """<body><div id="preview" class="wrap connections">
<strong>Offline preview</strong><span>Sample data only</span>
<select id="demoMode" aria-label="Preview mode">
<option value="global">Global</option><option value="private">Private only</option>
<option value="offline">Offline LAN</option></select>
<button id="palette">Switch theme</button>
<button id="visitorPreview" hidden>View as visitor</button></div>""")
    code = code[:code.index("async function api(")] + demo + code[code.index("function tag("):]
    start = code.index("  const response = await fetch")
    end = code.index(".filter(site =>", start)
    code = code[:start] + "  catalogue = " + (UI / "sites.json").read_text().strip() + code[end:]
    code = code.replace('window.open(chosen.url,"_blank","noopener,noreferrer");',
                        'warn("Preview only. No connection was made.");')
    assert "fetch(" not in code and "window.open" not in code
    press = (UI / "studio.js").read_text().replace("__PRINT_CATALOG__", json.dumps(studio.catalog()))
    scripts = "\n".join((UI / script).read_text() for script in ("collection.js", "bulletins.js")) + "\n" + press + "\n" + (UI / "workshop.js").read_text() + "\n" + code
    html = html.replace("</body>", "<script>"+scripts+"</script></body>")
    licenses = "\n".join((FONTS / (f+"-OFL.txt")).read_text() for f in ["chakrapetch","rajdhani"])
    out = ROOT / "out/meshtor-wireframe.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html+"\n<!--\n"+licenses+"\n-->\n", encoding="utf-8")
    settings = html.replace("</body>", """<script>
window.addEventListener("load",async()=>{
  await api("select-stack",{id:Object.keys(designs)[0]});
  await refresh();
  preferences();
},{once:true});
</script></body>""")
    out.with_name("meshtor-designs.html").write_text(settings+"\n<!--\n"+licenses+"\n-->\n", encoding="utf-8")
    demo = html.replace("<title>Internets</title>", "<title>MeshTor OS · Studio preview</title>")
    demo = demo.replace("</body>", """<script>
window.addEventListener("load", () => document.getElementById("openStudio").click(), {once:true});
</script></body>""")
    out.with_name("meshtor-studio.html").write_text(demo+"\n<!--\n"+licenses+"\n-->\n", encoding="utf-8")
    sample = (ROOT / "tools/preview-club.js").read_text()
    club = html.replace("<title>Internets</title>", "<title>Ferry Club · Offline Studio preview</title>")
    club = club.replace("function tag(name, content, cls) {", sample + "\nfunction tag(name, content, cls) {")
    out.with_name("meshtor-workshop.html").write_text(club+"\n<!--\n"+licenses+"\n-->\n", encoding="utf-8")


if __name__ == "__main__":
    main()
