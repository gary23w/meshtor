# Display, graphics and sound

[Desktop tour](desktop.md) · [Rain benchmark](graphics.md) · [VM setup](build.md#trying-a-build)

Click the hat or press **Super+Space**, then open **Settings**. Choose **Display** to change what your screen shows, **Graphics** to control rendering or **Sound** to change the playback device. Press **Ctrl+K** in Home and search for `resolution`, `gpu` or `volume` to jump to a panel.

![The three device controls beneath the desktop themes in Loom](loom-settings.png)

## Try a new resolution or refresh rate

1. Open **Display**. Select the screen, resolution and refresh rate. **Preferred mode** picks the mode recommended by that screen.
2. Choose **Apply display**. Check that text is legible and all sides of the desktop fit.
3. Choose **Keep changes** within 15 seconds. **Revert** restores the previous mode immediately. If the screen goes blank, wait for automatic rollback.
4. To return to automatic settings at next sign-in, use **Forget saved modes**. If a saved mode causes trouble at startup, boot **Safe graphics**.

Check **Preview** against the confirmation dialog. Both show the mode being tested. In this example, the desktop stays at 4:3 and the extra width becomes side margins. The [single-window VirGL launcher](build.md#trying-a-build) handles this on the host. Other viewers have their own scaling controls.

![Loom shows a 4:3 preview centered in a wide VM window](loom-display-fit.png)

The [desktop startup code](../rootfs/usr/local/bin/live-desktop) checks display settings before starting Home and the taskbar. [Automatic selection](../rootfs/usr/local/lib/meshtor/rendering.py) keeps the native panel resolution and uses advertised refresh rates. It leaves multi-display layouts alone. Only the VirtIO `Virtual-1` display gets a synthetic 1280 × 800 timing. A live session discards changes at shutdown.

## Check which renderer is active

![Loom Graphics showing the software renderer in a virtual machine, acceleration controls and Rain targets](loom-graphics.png)

**Graphics processor** reports the active OpenGL renderer. In this VM, `llvmpipe` means the CPU is drawing frames. Turning on **Hardware acceleration** permits a GPU when the session detects one. It cannot add a GPU to a running VM.

| Symptom | What to try |
| --- | --- |
| Blank or flickering Web pages | Turn off **GPU compositing in Web** and reopen Web. |
| Artifacts in several apps | Turn off **Hardware acceleration**, then reopen Web, Garrett and Rain. |
| Trails while dragging windows | Try **Window buffering**. Start with **Automatic**. This setting applies immediately. |
| Stuttering while typing | Run [Rain](graphics.md) alongside Terminal. Compare frame times with the same window size before and after each change. |

On accelerated VirtIO, **Automatic** keeps copies of Home and Tools so switching back to them takes less redraw work. Web draws the local Internets dashboard in software on VirtIO. Websites remain eligible for GPU compositing when enabled. This keeps the dashboard from competing with other apps for GPU time when it is covered.

`rain --minute` targets 120 frames per second. `rain --target 200 --minute` requests a five-millisecond frame budget. The benchmark leaves your display refresh rate alone. A virtual machine can draw more frames than its host window shows.

## Test sound

Choose **Sound**, select the default output and check the volume and mute controls. Play a test sound. After connecting speakers or headphones, use **Refresh devices**. **Advanced mixer** shows per-app levels, ports and profiles. A detected input device has separate level and mute controls.

The [VM launcher](../tools/live_pair.py) supports playback only. If the guest shows no output, check the host audio backend and restart the VM with audio enabled. The Windows `-NoAudio` switch omits the virtual sound card. A missing microphone is expected in this configuration.

## For image builders

| Setting | Effect |
| --- | --- |
| `MESHTOR_ACCELERATED` | The live session sets this after probing OpenGL. Leave it under automatic detection. |
| `MESHTOR_SOFTWARE_RENDERING=1` | Requests software rendering before launching affected apps. |
| `MESHTOR_WINDOW_BACKING` | Overrides automatic window buffering. Use `1` to enable it or `0` to disable it. |
| `WEBKIT_DISABLE_DMABUF_RENDERER=1` | Disables the accelerated Web path for new Web processes. |

The [VM helper](../tools/live_pair.py) chooses the virtual GPU before boot. Use the [desktop response checks](desktop-response.md) for repeatable comparisons.
