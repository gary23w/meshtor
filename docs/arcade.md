# Offline 3D games and the flight benchmark

[Demos and designs](demos.md#games-and-graphics) · [Graphics tests](graphics.md) · [Start a live session](installation.md#first-boot)

![Games on the 0.7.0 live desktop](arcade.png)

## Steam for Linux

Open **Games → Steam** to review an optional Debian installation. [Read the storage, privacy and game compatibility notes](loom.md#steam-for-linux) first. Valve can associate activity with your account. MeshTor keeps direct internet traffic blocked.

## Luanti and Minetest Game

[![The first walk through the forest in a new Highlands world](demos/highlands.png)](demos/highlands.png)

Open **Games → Luanti · Minetest** or search for **Luanti** in Start. The first launch creates a single-player creative world named Highlands. Terrain generates as you move. Use WASD to walk, the mouse to look, Space to jump, I for inventory, left-click to dig and right-click to place a block. F5 shows the game's own performance overlay. Esc pauses the game.

The launcher uses a dedicated configuration and world under `~/.local/share/meshtor/luanti/`. It keeps existing settings and maps on subsequent launches. Use an installed desktop to keep your world between boots. A diskless live session loses its changes when it ends.

The hardware profile starts with a 112-block view range, FXAA and shadows. Software rendering starts at 60 blocks with shadows and FXAA disabled. Both profiles limit terrain and mesh workers and reduce the frame cap while unfocused. A 120 FPS cap is a ceiling. World generation, lighting, resolution and the graphics driver all affect the actual rate.

| [Meridian Rush](meridian-rush.png) | [Vesper Patrol](vesper-patrol.png) |
| --- | --- |
| ![A gold ring in the first sector](demos/rush.png) | ![Intercepting a wave of drones](demos/patrol.png) |

## Flight controls

Open **Games** from Start or search for **Meridian Rush** or **Vesper Patrol**. Both games play offline. Scores stay in the user's home folder. On a diskless live desktop they disappear when the session ends.

| Control | Meridian Rush | Vesper Patrol |
|---|---|---|
| Enter | Start, resume or retry | Start, resume or retry |
| A and D or left and right | Steer | Fly left and right |
| W and S or up and down | Accelerate or brake | Fly up and down |
| Space or left mouse button | Boost | Fire |
| P | Pause or resume | Pause or resume |
| R | Restart | Restart |
| F | Toggle fullscreen | Toggle fullscreen |
| F2 | Cycle scene scale | Cycle scene scale |
| Esc | Pause, then exit | Pause, then exit |

**Meridian Rush** has three sectors with 12 checkpoints apiece. Collect at least 12 gold rings and finish with a shield left. Rings refill boost and extend the score multiplier. Red barriers cost a shield. Brake before a tight turn.

**Vesper Patrol** has three waves of drones. Line up the reticle and hold fire. Enemy shots travel toward the position you occupied at launch. Move after the shot leaves the drone. Green crosses restore one shield.

Both games pause when they lose focus. The simulation uses 120 steps per second. A slow display may draw several simulation steps in one frame. The 3D scene starts at full resolution on hardware and half resolution on a software renderer. F2 cycles through 100%, 75% and 50% per axis. The text and instruments stay at window resolution. A large window may require a lower scene scale.

## Measuring frame pacing

Use `rain --meridian --minute --once --timings` for the scripted chase. Its camera, traffic and 88,210 triangles per frame stay fixed. The default render scale is 100%. Use `--scale 50` for a quarter of the scene pixels at the same output size. Use `rain --minute --once --timings` for Matrix Rain. The two games and their scores are independent of these measurements.

Save each run in a separate log and use `python3 tests/cadence.py --strict run.log`. The strict test requires every rolling second to meet the target and every interval to fit the frame budget, rounded up to a whole microsecond. The desktop's benchmark summary uses the engineering tolerances in [Graphics](graphics.md).

For the [isolated VM workload](graphics.md#concurrent-harness-test), use `tests/harness_load.py --disposable --apps --timings` in the guest, optionally adding `--meridian`. Pair this with `tests/display_input.py --disposable --garrett-chat` or `--meridian-chat` on the private host display. This types and removes a letter in a draft. It does not submit the draft. Never direct these probes at a user's desktop.

The optional guest flag `--cpu-reference` times a fixed 256 KiB CRC and a short integer sum at each health check. Add `--cpu-hz 16` to catch shorter bursts between checks. The sampler uses the existing half-second pause and skips missed samples. It reports thread CPU time in microseconds. Compare each workload against its own median in the same environment. A spike can help distinguish system-wide slowing from a long graphics wait. Treat it as a diagnostic run because sampling adds work.

The frame CSV records completed guest swaps. Use the separate host pixel measurements to evaluate visible motion and typing. Guest and host clocks have independent origins and may advance at different rates.

### Comparing CPU placement in a single VM

From a Windows source checkout, use `tools\open_live.ps1 -Iso .\image.iso -MemoryMiB 1024 -SpreadVcpus` with your ISO path. Omit `-SpreadVcpus` for the ordinary scheduler. The source launcher uses the QEMU installation inside WSL. Use the supplied preview launchers when comparing the packaged graphics bridge.

For a single desktop, run `python3 tools/live_pair.py IMAGE.iso --single --auto-graphics --memory-mib 1024`. After closing that session, repeat with `--spread-vcpus`. Keep the workload and host memory pressure comparable. Record the slowest rolling second, gaps in the VM window and late key responses for both runs.

This experimental switch asks QEMU to label its worker threads. After startup, the launcher tries to assign each KVM vCPU to a different core in the permitted Linux CPU set. At least two other cores must be available. GTK, graphics and disk threads keep their normal scheduling. If the topology or thread names are unavailable the launcher leaves placement to Linux. On a nested VM, the outer hypervisor still controls the physical cores. No host scheduling policy or system setting is changed. A busy selected core can increase wait times.
