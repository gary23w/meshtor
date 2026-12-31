"""Disposable offline guest fixture for display_input.py --disposable --web.

Run only on the VM without a network adapter. The document is generated
in memory. No route, credentials, browser profile or remote site is used.
"""
from pathlib import Path
import sys


def main():
    if {device.name for device in Path("/sys/class/net").iterdir()} != {"lo"}:
        raise SystemExit("Use a disposable VM with no network adapter")
    sys.path.insert(0, "/usr/local/lib/meshtor")
    from web import Gtk, WebTabs
    tabs = WebTabs(quick=True)
    page = tabs.current()
    # Keep a real, keyboard-operable dropdown with just the tools icon and label.
    assert isinstance(page.shield, Gtk.MenuButton)
    assert page.shield.get_popover() == page.options
    icon, label = page.shield.get_child().get_children()
    assert isinstance(icon, Gtk.Image) and label == page.mode
    border = page.shield.get_style_context().get_border(Gtk.StateFlags.NORMAL)
    assert not any((border.left, border.right, border.top, border.bottom))
    tabs.gate.detach(page)
    page.scope = ("https", "example.org")
    page.scripts = page.enabled = True
    page.site = page.attach(False, "socks5://127.0.0.1:9")
    page.views.set_visible_child(page.outside)
    # This uses the production WebKit settings and origin policy. load_html
    # supplies every byte locally. Each keystroke changes half of 1,000 rows.
    page.site.load_html("""<!doctype html><meta charset="utf-8">
    <style>
      body {margin:0;background:#0a1621;color:white;font:18px sans-serif}
      header {padding:16px 90px;height:108px;box-sizing:border-box;
              background:#142b3a;border-top:5px solid #2ecda0}
      input {display:block;width:440px;font:20px sans-serif;padding:8px;margin-top:6px}
      section {padding:12px 90px;height:48px;box-sizing:border-box;border-bottom:1px solid #385361}
      strong {display:inline-block;min-width:180px;color:#71f0d6}
    </style>
    <header>MeshTor Web · Offline list test<input aria-label="Filter" placeholder="Filter 1,000 entries"></header>
    <main></main>
    <script>
      const main = document.querySelector('main'), filter = document.querySelector('input');
      const rows = Array.from({length:1000}, (_, i) => {
        const row = document.createElement('section'), label = document.createElement('strong');
        label.textContent = (i % 2 ? 'Web' : 'Local') + ' ' + (i+1);
        row.append(label, document.createTextNode('Sample entry ' + (i+1)));
        main.append(row);
        return [row, label.textContent.toLowerCase()];
      });
      filter.oninput = () => {
        const term = filter.value.toLowerCase();
        for (const [row, text] of rows) row.hidden = !text.includes(term);
      };
    </script>""", "https://example.org/")
    Gtk.main()


if __name__ == "__main__":
    main()
