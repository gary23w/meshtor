"""Measure key-to-display and click-to-display on one isolated QEMU window.

Run only on a private 1600x950 Xvfb with the disposable UI probe. The script
uses XTest for real host input and polls the host framebuffer. No network,
guest clipboard, credentials or persistent profile are involved. Add --rain
to sample visible motion, then type in a terminal over the same scene.
Use --rain-minute for a second, minute-long run with 42 seconds of typing.
The signed harness test types in Terminal for 56 seconds unless using --mixed.
Use --garrett-chat for unsent strokes in the Chat composer with the same load.
Use --meridian-chat instead when harness_load.py is running --meridian.
Use --storm-chat with harness_load.py --storm to label the heavier flight.
Use --harness after harness_load.py has reported HARNESS READY.
Use --signed-harness for the official Garrett build, which pauses its
own animation when unfocused. Use --mixed for 32 seconds of typing,
then --settings when the guest reports SETTINGS READY.
Use --garrett-rain on a fresh diskless, offline guest to measure the app,
or --garrett-work to type into the unsaved local endpoint field and a terminal.
Use --apps for launch, Web scrolling and navigation on an offline guest.
Use --settings on a fresh desktop to exercise tabs and the resolution menu without applying.
Use --web with the offline web_interaction.py fixture already in front.
"""
import ctypes as c
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

x = c.CDLL("libX11.so.6")
xt = c.CDLL("libXtst.so.6")
ptr, xid, n = c.c_void_p, c.c_ulong, c.c_int


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, list(args)
    return fn


class XImage(c.Structure):
    _fields_ = [("width", n), ("height", n), ("xoffset", n), ("format", n), ("data", ptr)]


def run():
    if (os.environ.get("DISPLAY") != ":187" or
            sys.argv[1:] not in (["--disposable"], ["--disposable", "--rain"], ["--disposable", "--rain-minute"],
                                 ["--disposable", "--apps"], ["--disposable", "--web"], ["--disposable", "--harness"],
                                 ["--disposable", "--signed-harness"], ["--disposable", "--mixed"],
                                 ["--disposable", "--garrett-chat"], ["--disposable", "--meridian-chat"],
                                 ["--disposable", "--storm-chat"],
                                 ["--disposable", "--garrett-rain"], ["--disposable", "--garrett-work"],
                                 ["--disposable", "--settings"]) or
            not re.fullmatch(r"/run/meshtor-pair\.[a-zA-Z0-9]{8}/display", str(Path.cwd())) or
            os.environ.get("XAUTHORITY") != str(Path.cwd() / "auth") or not Path("peer1.sock").is_socket()):
        raise SystemExit("Use a disposable display.")
    d = bind(x, "XOpenDisplay", ptr, c.c_char_p)(None)
    root = bind(x, "XDefaultRootWindow", xid, ptr)(d)
    grab = bind(x, "XGetImage", ptr, ptr, xid, n, n, n, n, xid, n)
    free = bind(x, "XDestroyImage", n, ptr)
    press = bind(xt, "XTestFakeKeyEvent", n, ptr, n, n, xid)
    button = bind(xt, "XTestFakeButtonEvent", n, ptr, n, n, xid)
    motion = bind(xt, "XTestFakeMotionEvent", n, ptr, n, n, n, xid)
    symbol = bind(x, "XStringToKeysym", xid, c.c_char_p)
    code = bind(x, "XKeysymToKeycode", n, ptr, xid)
    flush = bind(x, "XFlush", n, ptr)
    info = subprocess.check_output(["xwininfo", "-name", "QEMU (MeshTor OS - Edge test)"], text=True)
    window = int(re.search("Window id: (0x[0-9a-f]+)", info)[1], 16)
    left, top, width, height = [int(re.search(k + r":\s+(-?\d+)", info)[1]) for k in
                                ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")]
    assert width == 1280 and 800 <= height <= 870
    top += height - 800
    bind(x, "XSetInputFocus", n, ptr, xid, n, xid)(d, window, 1, 0)

    def key(*names):
        keys = [code(d, symbol(v.encode())) for v in names]
        assert all(keys)
        for k in keys:
            press(d, k, 1, 0)
        for k in reversed(keys):
            press(d, k, 0, 0)
        flush(d)

    def move(xx, yy):
        motion(d, 0, left+xx, top+yy, 0)
        flush(d)
        time.sleep(.11)

    def click():
        for v in (1, 0):
            button(d, 1, v, 0)
            # In the heavy flight, separate the setup press and release so
            # a busy guest can see both. Timed keystrokes remain unchanged.
            if v and sys.argv[-1] == "--storm-chat":
                flush(d)
                time.sleep(.105)
        flush(d)

    def pixels(a, b, w, h):
        pic = grab(d, root, left+a, top+b, w, h, xid(-1), 2)
        assert pic
        data = c.string_at(XImage.from_address(pic).data, 4*w*h)
        free(pic)
        return data

    def measure(rect, action):
        before = pixels(*rect)
        started = time.perf_counter()
        action()
        while time.perf_counter()-started < 1.2:
            after = pixels(*rect)
            # Ignore cursor blinks and capture an actual text or content change.
            if before != after and sum(a != b for a, b in zip(before, after)) > 120:
                return round((time.perf_counter()-started)*1000, 1)
            time.sleep(.002)
        return -1

    def summary(name, values):
        valid = sorted(v for v in values if v > 0)
        print(name, "ms", *values, "median", statistics.median(valid) if valid else -1,
              "p95", valid[(95 * len(valid) - 1) // 100] if valid else -1,
              "worst", valid[-1] if valid else -1, "misses", len(values)-len(valid), flush=True)

    def typing(name, rect):
        key("m")
        time.sleep(.48)
        times = []
        for j in range(16):
            times.append(measure(rect, lambda: key("w" if j % 2 == 0 else "BackSpace")))
            time.sleep(.095)
        summary(name, times)

    if sys.argv[-1] == "--settings":
        # Fresh 1280x800 launcher, default theme. Do not touch Apply. Confirm
        # each selection changes the field while the active mode stays put.
        def tap(xx, yy):
            move(xx, yy)
            click()
            time.sleep(.35)

        try:
            tap(70, 490)
            tap(228, 355)
            current = (185, 367, 230, 24)
            selection = (716, 403, 78, 22)
            before = pixels(*current)
            initial = pixels(*selection)
            if len(set(before)) < 10 or len(set(initial)) < 10:
                raise RuntimeError("Display settings did not open")
            tabs, menus = [], []
            for i in range(10):
                for xx in (555, 730, 413):
                    move(xx, 257)
                    tabs.append(measure((185, 296, 470, 95), click))
                    time.sleep(.10)
                move(796, 415)
                menus.append(measure((187, 450, 240, 80), click))
                time.sleep(.08)
                key("End")
                time.sleep(.08)
                if i % 2:
                    key("Up")
                    time.sleep(.06)
                key("Return")
                time.sleep(.15)
                move(435, 417)
                if pixels(*current) != before or pixels(*selection) == initial:
                    raise RuntimeError("Display changed or selection failed before Apply")
            summary("Settings tabs", tabs)
            summary("Resolution menu", menus)
            if -1 in tabs or -1 in menus:
                raise RuntimeError("Settings did not respond")
        finally:
            bind(x, "XCloseDisplay", n, ptr)(d)
        return

    if sys.argv[-1] in ("--apps", "--web"):
        from app_latency import exercise, web_interaction
        try:
            probe = exercise if sys.argv[-1] == "--apps" else web_interaction
            probe(key, move, click, pixels, measure)
        finally:
            bind(x, "XCloseDisplay", n, ptr)(d)
        return

    if len(sys.argv) == 3:
        # Give the launcher time to appear after the graphics mode switch.
        # The sampled QEMU region excludes the terminal and pointer and is
        # independent of guest swap or paint measurements.
        time.sleep(2.5)
        composer = sys.argv[-1] in ("--garrett-chat", "--meridian-chat", "--storm-chat")
        harness = composer or sys.argv[-1] in ("--harness", "--signed-harness", "--mixed")
        if not harness:
            move(157, 151)
            click()
            time.sleep(.45)

        def motion_sample(name, seconds, terminal=None, rect=(1120, 300, 104, 96), second=None,
                          has_letter=None):
            last_pixels = pixels(*rect)
            other = pixels(*second) if second else None
            # A VM host may be slewing its clock. Observe the same frames
            # with an independent time base without changing key deadlines.
            raw_clock = getattr(time, "CLOCK_MONOTONIC_RAW", None)
            raw_times, sent_raw = [], []
            if raw_clock is not None:
                raw_start = raw_previous = time.clock_gettime(raw_clock)
            start = previous = next_key = time.perf_counter()
            prior = start
            gaps = []
            times, responses = [], []
            waiting = None
            count = 0
            while time.perf_counter() - start < seconds:
                if terminal and next_key < start + seconds - .05 and time.perf_counter() >= next_key:
                    if waiting is not None:
                        responses.append(-1)
                    waiting = pixels(*terminal)
                    # A previous key may still be in flight. Never accept a
                    # glyph already on screen as a response to the next key.
                    armed = has_letter is None or has_letter(waiting, count % 2)
                    sent = time.perf_counter()
                    if raw_clock is not None:
                        sent_raw.append(round(time.clock_gettime(raw_clock) * 1e6))
                    key("w" if count % 2 == 0 else "BackSpace")
                    count += 1
                    next_key = sent + .125
                current = pixels(*rect)
                if current != last_pixels:
                    now = time.perf_counter()
                    if raw_clock is not None:
                        raw_now = time.clock_gettime(raw_clock)
                        raw_times.append((raw_now - raw_previous) * 1000)
                        raw_previous = raw_now
                    times.append((now - previous) * 1000)
                    previous, last_pixels = now, current
                if second:
                    patch = pixels(*second)
                    if patch != other:
                        now = time.perf_counter()
                        gaps.append((now - prior) * 1000)
                        prior, other = now, patch
                if waiting is not None:
                    changed = pixels(*terminal)
                    if has_letter and not armed:
                        armed = has_letter(changed, (count - 1) % 2)
                    elif (has_letter(changed, count % 2) if has_letter else
                          changed != waiting and sum(a != b for a, b in zip(waiting, changed)) > 120):
                        latency = time.perf_counter() - sent
                        responses.append(round(latency * 1000, 1) if latency <= .125 else -1)
                        waiting = None
                time.sleep(.002)
            elapsed = time.perf_counter() - start
            if raw_clock is not None:
                raw_end = time.clock_gettime(raw_clock)
                if terminal:
                    # Save raw timestamps after measuring, never input contents.
                    print("SAMPLES", round(raw_start * 1e6), *(round(t * 1000) for t in raw_times))
                    print("INPUT", *sent_raw)
                raw_elapsed = raw_end - raw_start
                print(name, "CLOCK_MONOTONIC_RAW updates/s", round(len(raw_times) / raw_elapsed, 1),
                      "worst gap ms", round(max(max(raw_times, default=0), (raw_end - raw_previous) * 1000), 1),
                      "raw s", round(raw_elapsed, 4), "monotonic s", round(elapsed, 4), flush=True)
            print(name, "visible updates/s", round(len(times) / elapsed, 1),
                  "p95 ms", round(sorted(times)[int(.95 * len(times))], 1) if times else "frozen",
                  "worst gap ms", round(max(max(times, default=0), (start + elapsed - previous) * 1000), 1),
                  "keys", count, flush=True)
            if second:
                print("Garrett visible updates/s", round(len(gaps) / elapsed, 1),
                      "worst gap ms", round(max(max(gaps, default=0), (start + elapsed - prior) * 1000), 1),
                      flush=True)
            if terminal:
                if waiting is not None:
                    responses.append(-1)
                summary("Garrett under load" if composer else "terminal under load", responses)
                if not responses or -1 in responses:
                    raise RuntimeError("Incomplete typing response")
            if second and not gaps and sys.argv[-1] == "--harness":
                raise RuntimeError("No visible Garrett updates")
            if not times:
                raise RuntimeError("No visible rain in the guest")

        if harness:
            def check_desktop():
                # A blank output can still report high in-guest swap rates.
                if len(set(pixels(20, 50, 1220, 18))) < 10:
                    raise RuntimeError("No desktop visible on the host")

            try:
                check_desktop()
                if composer:
                    # Offline Loom desktop. Do not send messages. Locate
                    # actual glyph strokes, excluding the blinking caret.
                    # A click on the inactive client can just raise the window.
                    move(804, 18)
                    if hasattr(time, "CLOCK_MONOTONIC_RAW"):
                        print("RAISE", time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) // 1000, flush=True)
                    click()
                    # A cold WebKit view can still be mounting its first tab.
                    # Re-select the same tab before calibrating, never during
                    # scoring. A missing glyph still fails the measurement.
                    if sys.argv[-1] == "--storm-chat":
                        # Keep the same exposed strip and report focus stalls
                        # separately from the subsequent 53 seconds of typing.
                        motion_sample("Storm raising Garrett", .9, rect=(98, 255, 90, 120))
                    else:
                        time.sleep(.9)
                    move(481, 54)
                    click()
                    time.sleep(.42)
                    move(481, 54)
                    click()
                    time.sleep(.38)
                    move(728, 612)
                    click()
                    move(135, 702)
                    field = (618, 593, 70, 28)
                    def mask(raw):
                        return {i for i, r in enumerate(raw[2::4]) if r > 110}
                    def press_and_read(symbol):
                        key(symbol)
                        time.sleep(.22)
                        return mask(pixels(*field))
                    base = press_and_read("m")
                    glyphs = press_and_read("w")
                    strokes = glyphs - base - press_and_read("BackSpace")
                    if len(strokes) < 9 or len({i % field[2] for i in strokes}) < 4:
                        raise RuntimeError("No verified Chat composer letter")
                    def has_letter(raw, wanted):
                        fraction = len(mask(raw) & strokes) / len(strokes)
                        return fraction > .75 if wanted else fraction < .25
                    scene = {"--storm-chat": "Meridian Storm", "--meridian-chat": "Meridian"}.get(sys.argv[-1], "Rain")
                    motion_sample(scene + " beside Garrett", 53, field, (98, 255, 90, 120),
                                  has_letter=has_letter)
                    check_desktop()
                    return
                move(122, 702)
                key("m")
                time.sleep(.2)
                # The load terminal runs cat, so the echo starts at column one.
                motion_sample("Rain beside Garrett", 32 if "--mixed" in sys.argv else 56, (640, 325, 116, 70),
                              (98, 255, 90, 120), (398, 131, 85, 87))
                check_desktop()
            finally:
                bind(x, "XCloseDisplay", n, ptr)(d)
            return

        if sys.argv[-1] in ("--garrett-rain", "--garrett-work"):
            key("Control_L", "Alt_L", "t")
            time.sleep(2.2)
            for letter in "garrett --local":
                key({"-": "minus", " ": "space"}.get(letter, letter))
                time.sleep(.08)
            key("Return")
            time.sleep(6)
            # Fresh profile, light theme. Open Settings, Models, then Dark.
            for xx, yy in ((360, 56), (361, 169), (171, 21)):
                move(xx, yy)
                click()
                time.sleep(.55)
            time.sleep(1.1)
            for x0, y0 in ((331, 57), (332, 165)):
                blue, green, red = pixels(x0, y0, 1, 1)[:3]
                if not (red < blue < green and 25 < green < 65):
                    raise RuntimeError("Expected the dark Settings and Models tabs")
            motion_sample("Garrett Models at rest", 7.5, rect=(55, 315, 112, 109))
            if "--garrett-work" in sys.argv:
                # Fresh offline local mode. Avoid the Save button entirely.
                # Compare the actual strokes of a letter with and without it.
                # A blinking caret or moving rain must not count as a response.
                move(871, 482)
                click()
                time.sleep(.25)
                key("m")
                time.sleep(.3)
                threshold = bytes(int(x > 85) for x in range(256))

                def field():
                    return pixels(649, 469, 244, 26)[2::4].translate(threshold)

                empty = field()
                key("w")
                time.sleep(.25)
                letter = field()
                key("BackSpace")
                time.sleep(.25)
                restored = field()
                strokes = [i for i, value in enumerate(letter) if value and not empty[i] and not restored[i]]
                if len(strokes) < 15 or len({i % 244 for i in strokes}) < 5:
                    raise RuntimeError("Could not identify a typed letter in Garrett")

                def coverage():
                    sample = field()
                    return sum(sample[j] for j in strokes) / len(strokes)

                responses = []
                for i in range(48):
                    writing = i % 2 == 0
                    previous = coverage()
                    start = time.perf_counter()
                    key("w" if writing else "BackSpace")
                    latency = -1
                    while time.perf_counter() - start < .125:
                        # Matching an old frame after a missed event is not a
                        # fast echo. Require an actual transition for this key.
                        lit = coverage()
                        if ((writing and previous < .25 and lit > .75) or
                                (not writing and previous > .75 and lit < .25)):
                            latency = round(1000 * (time.perf_counter() - start), 1)
                            break
                        previous = lit
                        time.sleep(.002)
                    responses.append(latency)
                    time.sleep(max(0, start + .125 - time.perf_counter()))
                summary("Garrett Models field", responses)
                key("Escape")
                key("Control_L", "Alt_L", "t")
                time.sleep(1.7)
                key("m")
                time.sleep(.4)
                # Openbox puts the second terminal in the lower right.
                # Keep the animation probe in the exposed left margin.
                motion_sample("Garrett with terminal", 6, (616, 304, 84, 22), (55, 315, 112, 109))
                if -1 in responses:
                    raise RuntimeError("Incomplete Garrett field response")
            bind(x, "XCloseDisplay", n, ptr)(d)
            return

        key("Control_L", "k")
        time.sleep(.3)
        for letter in "rain":
            key(letter)
            time.sleep(.08)
        time.sleep(.25)
        key("Return")
        time.sleep(2.3)
        motion_sample("rain", 2.5)
        key("Control_L", "Alt_L", "t")
        time.sleep(1.7)
        key("m")
        time.sleep(.48)
        motion_sample("rain with terminal", 3, (155, 48, 84, 22))
        if "--rain-minute" in sys.argv:
            # Clear the scratch line and close the test terminal. At the
            # default window size the 60 s button sits left of Run again.
            key("Control_L", "u")
            key("Control_L", "d")
            time.sleep(4.75)
            move(1075, 81)
            click()
            time.sleep(2.5)
            move(1060, 650)
            motion_sample("minute at rest", 6)
            key("Control_L", "Alt_L", "t")
            time.sleep(1.8)
            key("m")
            time.sleep(.48)
            motion_sample("minute with terminal", 42, (155, 48, 84, 22))
            key("Control_L", "u")
            key("Control_L", "d")
            time.sleep(11.5)
        bind(x, "XCloseDisplay", n, ptr)(d)
        return

    move(157, 151)
    click()
    time.sleep(.55)
    latencies = []
    for j in range(12):
        move(208, 405 if j % 2 == 0 else 151)
        latencies.append(measure((325, 81, 145, 24), click))
        time.sleep(.18)
    summary("navigate", latencies)
    key("Control_L", "k")
    time.sleep(.28)
    typing("launcher", (505, 81, 95, 23))
    key("Escape")
    time.sleep(.5)
    key("Super_L", "b")
    time.sleep(2.3)
    key("Control_L", "l")
    time.sleep(.35)
    typing("address", (138, 63, 155, 29))
    key("Control_L", "Alt_L", "t")
    time.sleep(2.2)
    typing("terminal", (155, 48, 84, 22))
    bind(x, "XCloseDisplay", n, ptr)(d)


if __name__ == "__main__":
    run()
