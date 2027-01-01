# Testing graphics and input

| [Rain](demos/rain.png) | [Meridian](demos/meridian.png) | [Meridian Storm](#meridian-storm) |
| --- | --- | --- |
| ![Green glyphs falling in Rain](demos/rain.png) | ![Sunset chase in Meridian](demos/meridian.png) | ![Night flight through a storm](demos/storm.png) |
| `rain` | `rain --meridian` | `rain --storm` |

Open **Settings → Rain benchmark** or press **Ctrl+K** in Home, type **rain** and press Enter. The benchmark also runs from a terminal with `rain`. It starts only on request, needs no network or sign-in and writes no results to disk. Press Esc to close it.

Use the size you normally work at. After the first run, resize the window if needed, choose **Run again** and leave it visible. On a second run open Terminal with **Ctrl+Alt+T** and type while watching the rain. Also try switching launcher pages, dragging a window and scrolling in Web. If the animation catches or keys appear late, investigate that configuration even when the test passes.

![Loom Graphics settings with the active renderer, window buffering and Rain controls](loom-graphics.png)

See [display, graphics and sound](graphics-settings.md) for changing the renderer, refresh rate and VM audio.

### WSL display verification

The VM launcher checks the selected renderer at startup. On a WSL bridge with a verified D3D12 renderer and no X11 DRI3 extension, it tries a small EGL window, checks a pixel and swaps buffers. The alternative window path is used only if the draw succeeds and EGL reports the same hardware adapter as GLX. If that test fails, the previous path stays in place. Explicit environment settings and the 2D option remain available.

The verified WSL path sets `LIBGL_ALWAYS_SOFTWARE=1` together with `GALLIUM_DRIVER=d3d12` for that QEMU process. The first option selects the [Mesa EGL fallback](https://docs.mesa3d.org/egl.html). The second requests the [Gallium D3D12 driver](https://docs.mesa3d.org/drivers/d3d12.html). Verify the effective result with `glxinfo -B` in the guest and check the adapter, acceleration flag and desktop session report. Direct rendering alone can also occur on CPU renderers. None of these bridge settings is written to the ISO.

## Reading the result

The test draws 280 streams of 24 glyphs plus 1,200 streaks using a single indexed OpenGL draw and a local font atlas. Its own GTK window exercises the desktop separately from Garrett. The amount of work stays fixed during a run. The clock controls motion so slow frames don't slow down the simulation.

Each glyph faces the camera. The 64 grayscale glyphs share a single texture, with bilinear filtering up close and trilinear filtering at a distance. The smallest mipmap keeps four texels per glyph edge to limit blending between neighboring letters. Streaks use their actual overlap with each pixel. At fractional widths this spreads brightness across adjacent pixels as the streak moves. The base texture uses 256 KiB and the five levels together use 341 KiB before driver alignment. No extra full-screen buffer is needed.

To check coverage on a private X11 display with the guest's Python and OpenGL libraries, add the directory containing `rain.py` and `rain.vert` to `PYTHONPATH` and run `python3 tests/rain_coverage.py --disposable`. This renders an isolated 0.8-pixel streak through the production shaders at 17 offsets spanning one pixel. Its summed brightness must stay within 0.015 of 0.8. The test reads pixels synchronously, so run it separately from a timing sample.

After a one-second warmup, the test counts intervals between OpenGL buffer swaps for ten seconds. On X11, SDL supplies the OpenGL context and swap for a GTK child window. The test requests immediate swaps and paces them against a 120 FPS clock. If that context is unavailable, it measures completed GTK GLArea paints instead. A GPU fence limits pending work to one frame, and the last frame must finish before scoring. The test reports the render size in pixels. A resized or minimized test needs another run. Use **Run for 60 s** or `rain --minute` for a longer sample.

Choose 120 FPS for normal runs or 200 FPS for a stress test. The size and workload stay the same. On Linux with Python timer support, a periodic monotonic timer wakes the drawing thread without spinning. Delayed expirations are consumed together and only a real swap counts.

| Check | 120 FPS | 200 FPS |
| --- | ---: | ---: |
| Average rate | At least 114 FPS | At least 190 FPS |
| 95th percentile | At most 10 ms | At most 6 ms |
| Late frames | At most 1% over 12.5 ms | At most 1% over 7.5 ms |
| Longest frame | Less than 25 ms | Less than 15 ms |

These are local engineering goals. The 99th percentile shows the time that 99% of frames met or beat. A single long freeze can fail a run with a high average. A result over 100 FPS on a 60 Hz monitor measures rendering throughput. The panel can still show only 60 distinct refreshes each second.

## Meridian Storm

[![A glider racing through reflections in the wet streets of Meridian Storm](demos/storm.png)](demos/storm.png)

Search Home for **Meridian Storm benchmark** or open it under **Settings → System**. The first run lasts 30 seconds after warmup. For a repeatable one-minute run from a graphical terminal, use `rain --storm --once --minute --timings --target 120 --scale 100`. Press Esc to stop. Nothing runs in the background when the benchmark is closed.

| Work per frame | Meridian | Meridian Storm |
| --- | ---: | ---: |
| Aircraft, including the lead glider | 97 | 385 |
| Solid geometry passes | 1 | 2 |
| Submitted triangles, including rain | 88,210 | 639,140 |
| Wind field sampled by the CPU | — | 64 MiB |
| Moving drops sent to the GPU | — | 24,576 |
| Dynamic weather upload | — | 768 KiB |

The extra pass draws the reflected skyline, traffic and elevated tracks. The road shader distorts and filters that image. The CPU samples a deterministic wind field for every drop. The storm fronts, moon and glare are procedural. Submitted triangles include surfaces outside the view. The upload count is the amount given to OpenGL, independent of how a driver transfers it.

Storm clips reflected geometry at road height before shading. The city and aircraft share static vertices wherever position, material and the face normal used by the shader permit it. The renderer skips hidden faces on closed boxes and reverses the winding test for the mirror. Wings, gates and turbine blades remain two sided.

Storm draws both city views before sampling this frame's wind. An early OpenGL flush lets the GPU work while the CPU calculates the rain. On the direct SDL path, Storm skips this extra call when the previous fence wait and swap together took less than a quarter of a frame. The renderer still waits on the previous frame's fence and submits all the work.

On a virtual GPU, Storm can submit both city views and compute the wind while the previous frame finishes. It waits on the fence before reusing the particle buffer. Resizing still waits before changing the render targets. Native drivers and the other scenes keep the wait at the start of the frame. The reported fence time is counted separately from submission time in both paths.

Only the rain pass reads the streamed particle buffer. The wind field stores a neighboring layer's sample in a spare byte and requests large pages for that allocation where supported. Ordinary pages work too. The CPU computes repeated drop positions once per axis and speed. It also finds the depth wrap points once per frame so that individual drops can use comparisons in place of division and rounding. The scene, resolution, weather samples and submitted triangle count stay fixed.

With `--timings`, Storm reports the eight longest intervals by frame number. The weather columns give thread CPU time and wall time. The other columns time setup, mirror and city submission, the early OpenGL flush (`kick`), the particle upload and draw, and the final display pass. That pass separates rebinding the display, restoring render state, drawing the composite and creating the fence. Draw CPU includes the prior fence wait and excludes weather. On Linux, the thread row covers the whole draw including weather and lists user and kernel CPU time, minor and major faults and voluntary and involuntary context switches.

Storm stores fixed-width timing records in compact buffers and unpacks them after the last frame. Compare these spans with the swap and fence wait in the slowest-frame report. Submission time already includes weather and the early flush. A long wall interval with little thread CPU can include waiting inside a driver. These measurements do not time shader execution or physical display refresh directly.

For a separate diagnostic run use `rain --storm --once --minute --timings --gpu-time`. You can also add `--gpu-time` to the disposable Storm harness command below. Keep the original run for scoring. Timer queries can change driver scheduling.

The diagnostic brackets the final composite draw with [OpenGL elapsed queries](https://registry.khronos.org/OpenGL/extensions/ARB/ARB_timer_query.txt). It checks an old query before reusing its slot, always draws the frame, and prints one nanosecond value per measured interval after the test. A value of `-1` means unavailable, zero or clipped. This requires at least 32 counter bits. Compare the same frame numbers against the CPU-side screen and fence times. Long elapsed times may include idle gaps in the graphics queue. They cannot measure the physical screen or attribute a pause to a particular driver.

Start at **100%**. Increase to **150%** or **200%** to raise pixel work while keeping the aircraft, geometry and weather count fixed. At 200% each offscreen pass covers four times as many pixels. The renderer rejects targets above 8,388,608 pixels and warns if less than 128 MiB is available when starting the weather simulation. It releases the wind field at the end of each run. It never reduces the workload to improve the score.

Storm applies the ordinary thresholds above and two extra checks. At 120 FPS at least 119 swaps must finish in **every rolling second**, allowing one boundary frame, and zero intervals may exceed **12.5 ms**. At 200 FPS the corresponding limits are 199 and 7.5 ms. The terminal reports the slowest frame, weather simulation CPU and elapsed time, and the process peak resident memory on Linux. The peak covers the process lifetime, including previous runs in the same window. The swap count cannot tell you how many updates reached the monitor.

To reproduce the four-core workload in a disposable offline UI guest, run

```sh
python3 tests/harness_load.py --disposable --apps --storm --scale 100 --timings --cpu-reference --cpu-hz 16 --split-cores
```

The last flag pins Garrett and Storm to different guest CPUs. Web, Mousepad and Terminal share the other two. Leave it off to test the guest scheduler. Separately verify that the host runs the four vCPU threads on different cores. Keep just one virtual machine running.

When the guest prints `HARNESS READY`, run `python3 tests/display_input.py --disposable --storm-chat` on the dedicated host test display. It measures visible motion while raising Garrett, then checks unsent letter and backspace echoes in Chat. Report missed echoes, the longest gap and the host update rate separately from the guest's swap rate. A VM window capture cannot measure physical panel scanout.

Use `python3 tests/cadence.py --strict guest.log` on the complete guest timing log to count intervals over budget. At 120 Hz this stricter test requires at least 120 swaps in every rolling second and no interval above 8,334 µs, including during focus changes. Compare the full minute even when typing feels smooth.

## Display selection

The live session looks for a refresh rate near 120 Hz on a single active output, keeping the current resolution. It uses only advertised timings on hardware. Existing rates at 119 Hz and above, multi-display layouts and the safe graphics boot option are left alone. The standard VirtIO guest at 1280 × 800 or with a small boot mode first tries a 1280 × 800 virtual mode at 120 Hz. If rejected it tries normal 1280 × 800 and then 1280 × 768. Check the active mode with `xrandr --current` and look for the asterisk.

**Software** means the GL renderer identified a software implementation. **Virtual GPU** includes VirGL. **OpenGL** means the renderer didn't identify itself as one of those. Check **Settings → Graphics** to see details of the current session. A virtual GPU can still depend on software on the host. None of these labels guarantee a smooth display.

- `rain --once` prints one result, closes, and returns 0 for a pass, 1 for a completed run below target or 2 for an interrupted run or a failed GL test. Run it from a graphical session with OpenGL 3.3.
- `rain --target 200 --minute` runs the five-millisecond frame budget for a minute. This leaves the desktop refresh rate and physical display unchanged.
- `MESHTOR_SOFTWARE_RENDERING=1 rain --once` requests Mesa software rendering for just that run. Compare like sizes on the same system.
- `MESHTOR_SOFTWARE_RENDERING=1 web` tests Web without hardware compositing. The local rain test does not enable WebGL or WebGPU for sites.

## Virtual machines

On accelerated VirtIO, **Automatic** window buffering keeps copies of Home and Tools so X11 can uncover them without asking the apps to redraw every control. Animated windows keep drawing directly. Other displays keep window buffering for dragging. To force buffering on or off for every window, set `MESHTOR_WINDOW_BACKING=1` or `0` before the live desktop starts.

In VirtIO guests, Web uses software compositing for its local start page to reduce graphics work while other apps are opening. Websites and video keep their existing acceleration settings. Run `mesh-graphics` to see the active mode and renderer.

Use `--auto-graphics` on the VM launcher to choose VirGL when the host reports direct hardware acceleration. Otherwise the launcher uses VirtIO 2D. The VM takes at most as many virtual CPUs as the host reports. The Windows launcher uses the default WSL distribution and discovers its user and KVM group each time.

The launcher keeps a working graphics driver. When WSL starts on software rendering, it checks for an accelerated Mesa D3D12 bridge. If Windows reports a single active display adapter, the launcher tries it first and verifies the renderer. With multiple active adapters, a mismatch or an unavailable hint, the driver chooses. Explicit driver, software and adapter choices take precedence. The guest has no host adapter preference.

### Concurrent harness test

In a fresh, offline UI probe with no network adapter, run `python3 tests/harness_load.py --disposable` as the desktop user. The guest fixture requires a private live boot with product name UI-1 or UI-2 and DISPLAY=:0. It opens the real local Garrett app, a terminal running cat, and a minute of digital rain. It calls the local server health endpoint twice per second without submitting a model request. Use `--target 200` to repeat at the higher target. Neither the fixture nor its instrumentation is part of the live desktop.

When the guest prints `HARNESS READY`, run the private host input probe with `--disposable --harness`. It checks for a visible desktop, samples an exposed region of each animation for 42 seconds and measures terminal text changes. A black output, missing input or either frozen animation invalidates a run. Keep the test display at 1280 × 800 and retain the default text size, initial Garrett theme and panel position.

### Launcher and other probes

For a diskless 1 GiB test use `python3 tools/live_pair.py /path/to/image.iso --single --memory-mib 1024 --auto-graphics` on a compatible KVM host with X11. Use `--virgl` to request VirGL explicitly or omit both flags to compare standard VirtIO. The normal launcher default is 2048 MiB (2 GiB) per VM. A single VM gets four virtual CPUs on hosts with at least six logical CPUs, otherwise up to three. Add `--offline` for no network card. The optional `--clipboard` opens a separate window for one text transfer at a time. Accelerated VirtIO sessions batch GTK 3 drawing in a local image. This respects an existing `GDK_RENDERING` setting. WebKit compositing and OpenGL apps still choose their own renderers.

Guest frame times exclude the display bridge and physical monitor. In the isolated 1280 × 800 QEMU setup for [display_input.py](../tests/display_input.py), run the existing `--disposable` input checks on a fresh guest. On another fresh guest use `--disposable --rain` to sample the host framebuffer while a terminal opens over the animation. Use `--disposable --rain-minute` to follow that test with a full minute including 42 seconds of typing. The script verifies the private test display before injecting input. It reports visible changes in a strip of rain and checks terminal response separately. Sampling may miss an update. Compare repeated runs and check the slowest frames.

For the application itself, start `garrett --local` without a model request. Switch to the dark palette and open **Settings → Models**. Leave the pointer still for at least ten seconds, then open a terminal over part of the window and type. The separately packaged Garrett binary determines that app's frame rate. With the local high-refresh preview, the exposed margin keeps moving while another window has focus. Minimized windows and chat do not require continuous rain rendering. Normal image builds still use the verified Garrett distribution.

The same private display test accepts `--disposable --garrett-rain` on a fresh, offline guest. It checks the active tab colors before it measures changes in the left margin of the Models page. Use `--disposable --garrett-work` to measure the same margin while typing in a second window. Keep the default text size, window geometry and initial light theme for that test.

## Recording frame times

Use `rain --minute --once --timings` to print the chronological frame intervals in microseconds at the end of a run. The timing line includes every scored interval. It contains no adapter identifiers. The final frame includes the wait for pending GPU work. The animation, pixel size and scoring thresholds are the same with or without logging.

When Linux exposes `CLOCK_MONOTONIC_RAW`, the host input probe also reports the visible update rate and longest gap using that clock. Compare the two elapsed times to spot clock corrections. The guest workload prints both elapsed times with `--timings`. Its interval starts when the apps are ready and ends when Rain exits. It can differ slightly from the scored minute. Neither clock check changes Rain's score.

In a VirtIO session, Home receives the renderer name from the initial graphics check through a private pipe. Other apps do not inherit the name in their environment. Returning to a device tab reuses controls if the detected state is unchanged. Explicit refreshes, device writes and mode trials still check the devices.

To examine a run, save the output of `rain --minute --once --timings` to `rain.log`. From the checkout run `python3 tests/cadence.py rain.log` with one complete run per file. For the 200 FPS stress test pass `--hz 200`. The report includes the fewest completed frames in any one-second window. A pause can span two fixed seconds, so check `rolling_min` alongside `aligned_min`.

## Reproducing the Settings delay

Use a single diskless, offline guest on the private display described above. Run `tests/harness_load.py --disposable --apps --settings` inside it. After `HARNESS READY`, run `python3 tests/display_input.py --disposable --settings` on the private host display. This switches between Graphics, Sound and Display 30 times, opens Resolution 10 times and checks that the selected size changes while the active mode stays the same. It never presses Apply. For a separate functional check, try 800 × 600 and Revert, then 640 × 480 and let the timer restore the original size.

The signed Garrett 1.1.79 application pauses its animation outside the focused window. Use `--signed-harness` with the host probe to measure the visible Rain updates and terminal echo separately. For a combined run start `tests/harness_load.py --disposable --apps --mixed --timings` in the test guest. When it reports `HARNESS READY`, start `tests/display_input.py --disposable --mixed` on the isolated host. When it reports `SETTINGS READY`, run the host probe with `--disposable --settings`. Keep the entire minute, including time spent changing tabs.

## Optional QEMU experiment

The two patches in [tools/qemu](../tools/qemu) apply to Ubuntu's QEMU source version `1:8.2.2+ds-0ubuntu1.20`. Apply them with `patch -p1` in a separate source tree and rebuild the x86-64 system emulator with KVM, VirGL, OpenGL and GTK support. Keep the matching firmware and data files available. The standard launcher works without the patches.

* [Early fences](../tools/qemu/early-fences.patch) adds the VirGL device property `early-fences=on`. Use `--early-fences` with `--virgl` or `--auto-graphics` in the patched launcher environment only. A renderer with a poll descriptor can notify the main loop of completion. Without a descriptor, pending work gets a 1 ms retry. Check the QEMU log for the active path.
* [Scanout merging](../tools/qemu/merge.patch) lets GTK on X11 present the latest shared texture once per host time slot when updates arrive close together. Set `MESHTOR_SCANOUT_HZ=120` for the 120 Hz experiment. Unset it to compare unmerged updates. It accepts 60–240 and leaves direct DMA buffer handling alone. This setting does not change the physical panel or guest refresh rate.

Use the same workload and geometry for each comparison. Check for other QEMU processes before boot and throughout measurement. Compare the number of visible updates, keyboard response deadlines and the slowest frames alongside the guest's average FPS.
