"""Host-visible interaction probes for display_input.py --disposable --apps.

Use an isolated 1280 × 800 guest with no network adapter, Peaceful,
Home in front and no apps open. Never submit forms or send messages.
"""
import math
import statistics
import time


def stats(name, values, budget):
    valid = sorted(v for v in values if v > 0)
    p95 = valid[math.ceil(.95 * len(valid)) - 1] if valid else -1
    missed = len(values) - len(valid)
    print(name, "ms", *values, "median", round(statistics.median(valid), 2) if valid else -1,
          "p95", p95, "misses", missed, "target", budget, flush=True)
    return not missed and p95 <= budget


def web_interaction(key, move, click, pixels, measure):
    # Check that the page reaches both horizontal edges before typing.
    stripe = bytes((160, 205, 46))
    if not all(stripe in pixels(x, 98, 1, 18) for x in (0, 1279)):
        raise RuntimeError("Expected the full-width offline Web fixture")
    move(243, 172)
    click()
    time.sleep(.25)
    # Watch the result rows, not the field or cursor.
    area = (90, 218, 130, 90)
    typing = []
    for j in range(24):
        typing.append(measure(area, lambda: key("BackSpace" if j % 2 else "w")))
        time.sleep(.16)
    move(495, 256)
    click()
    time.sleep(.2)
    scrolling = []
    for j in range(24):
        scrolling.append(measure(area, lambda: key("Page_Up" if j % 2 else "Page_Down")))
        time.sleep(.35)
    passed = stats("Filter-1000", typing, 100)
    if not stats("Scroll-1000", scrolling, 100) or not passed:
        raise SystemExit("Web interaction target missed")


def exercise(key, move, click, pixels, measure):
    move(165, 151)
    click()
    time.sleep(.6)
    # The label on the middle tile is obscured by the default windows.
    # Measure first visible feedback separately from actual interaction.
    tile = (611, 365, 78, 38)
    home = pixels(*tile)
    results = {}

    def wait_for(test):
        start = time.perf_counter()
        while time.perf_counter() - start < 5:
            if test():
                return
            time.sleep(.004)
        raise RuntimeError("Expected window change was not visible")

    def launch(name, keys):
        if pixels(*tile) != home:
            raise RuntimeError("Home is not in front before " + name)
        started = time.perf_counter()
        if keys:
            key(*keys)
        else:
            click()
        wait_for(lambda: pixels(*tile) != home)
        ms = round((time.perf_counter() - started)*1000, 1)
        print(name, "first visible change", ms, flush=True)
        results.setdefault(name, []).append(ms)
        if name == "Internets":
            # The bright library heading on the dark local page appears
            # after the WebKit view, not when GTK first maps the toolbar.
            def heading():
                red = pixels(112, 465, 165, 30)[2::4]
                return 300 < sum(value > 210 for value in red) < 2500
            wait_for(heading)
            results.setdefault("Library-painted", []).append(round((time.perf_counter()-started)*1000, 1))
        time.sleep(.65)

    def close():
        key("Alt_L", "F4")
        wait_for(lambda: pixels(*tile) == home)
        time.sleep(.28)

    # First and subsequent starts share the same guest kernel cache.
    for trial in range(3):
        for i, name in enumerate(("Internets", "Chat", "Games", "Friends", "Files", "Tools"), 1):
            launch(name, (str(i),))
            if i == 1:
                move(357, 277)
                click()
                time.sleep(.15)
                for j in range(8):
                    direction = "Page_Up" if j % 2 else "Page_Down"
                    results.setdefault("Web-scroll", []).append(
                        measure((120, 185, 140, 88), lambda: key(direction)))
                    time.sleep(.38)
                move(165, 151)
            close()
        for name, keys in (("Terminal", ("Control_L", "Alt_L", "t")),
                           ("Web", ("Super_L", "b")), ("Editor", ())):
            if not keys:
                move(671, 568)
            launch(name, keys)
            move(165, 151)
            close()
        for index in (1, 2, 3, 4, 5, 6):
            for y in (151 + 51*index, 151):
                move(174, y)
                results.setdefault("Navigate", []).append(measure((325, 81, 145, 24), click))
                time.sleep(.28)
        print("Completed app pass", trial + 1, flush=True)
    budgets = {"Navigate": 100, "Web-scroll": 100, "Library-painted": 2500}
    checks = [stats(name, series, budgets.get(name, 1000)) for name, series in results.items()]
    if not all(checks):
        raise SystemExit("Interaction target missed")
