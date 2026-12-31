# MeshTor OS benchmarks

[All guides](README.md) · [Released image and earlier tests](testing.md)

## Graphics on the 0.6.4 download

**Rain averaged 114.7 FPS and missed the 120 FPS target.** During the minute, 53 of 57 intervals lasting at least 25 ms ended before Settings opened. The longest took 135.3 ms. The stalls clustered around 15–17 and 33–34 seconds.

| Measurement | Published ISO |
| --- | ---: |
| Guest swaps in 60 seconds | 6,882 |
| 95th / 99th percentile frame times | 10.02 / 19.66 ms |
| Median / slowest fixed second | 120 / 20 frames |
| Slowest sliding second, starting at 32.926 s | 18 frames |
| Terminal changes seen before the next key | 244 / 252 |
| Settings tab changes and resolution menu opens | 30 / 30 and 10 / 10 |
| Local health checks | 119 / 119 |

The [published ISO](release-0.6.4.md) ran in one 1 GiB guest using the GPU setup and mixed workload described below. The host recorded only one VM at each of 64 checks. The guest reported at least 196 MiB of available memory. Windows was short of memory and WSL briefly stopped accepting commands during the run. These measurements do not establish which part of the system caused the stalls. Guest swap rates do not measure the physical display.

The [frame intervals](rain-0.6.4/published-gpu.csv) are rounded to microseconds. To recalculate, run `python3 tests/cadence.py docs/rain-0.6.4/published-gpu.csv`. The slowest full sliding second had fewer frames than any fixed second because the longest slowdown crossed a boundary.

## MeshTor OS 0.6.4 pre-release trials

### Graphics and input on the 0.6.4 candidate

**The GPU did not sustain 120 FPS.** Rain hit a median of 120 completed frames per second in every trial. The slowest one-second interval had just 47. The GPU typing run and the CPU run passed the [Rain scoring rules](graphics.md). All three mixed runs missed the target.

| Workload and raw intervals | Guest FPS | p95 | p99 | Longest | Frames over 12.5 ms | Slowest second | Key echoes on time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [GPU, typing](rain-0.6.4/typing1.csv) | 119.5 | 9.9 ms | 12.0 ms | 24.4 ms | 53 / 7,171 | 103 | 331 / 331 |
| [GPU, typing and Settings 1](rain-0.6.4/mixed1.csv) | 119.0 | 9.8 ms | 11.9 ms | 245.0 ms | 47 / 7,139 | 74 | 250 / 252 |
| [GPU, typing and Settings 2](rain-0.6.4/mixed2.csv) | 115.7 | 10.0 ms | 15.1 ms | 262.7 ms | 105 / 6,942 | 47 | 247 / 253 |
| [GPU, typing and Settings 3](rain-0.6.4/mixed3.csv) | 117.7 | 9.9 ms | 12.3 ms | 170.4 ms | 64 / 7,060 | 76 | 250 / 253 |
| [CPU, apps open](rain-0.6.4/software.csv) | 120.0 | 8.5 ms | 9.2 ms | 10.8 ms | 0 / 7,200 | 119 | No input |

The first candidate had SHA-256 `de1e1a84c4dc03de9e82394bdc1525b5ec4aa20ea3576428bfcbc51768fcdd30`. The final ISO adds a fallback for devices where the renderer name is unavailable at startup. It keeps a successful result when the user changes tabs while the driver is responding. The Rain workload and scoring are unchanged.

We ran a single diskless QEMU/KVM guest on WSL for each 60-second test. Each had four virtual CPUs, 1,024 MiB of RAM, a 1280 × 800 desktop and no network adapter. Rain drew at 1220 × 591 with Web, Mousepad, Terminal and the signed Agent Garrett 1.1.79 open in local mode. No AI model ran. Garrett pauses its animation in the background. GPU trials used [patched QEMU](graphics.md#optional-qemu-experiment), VirGL and D3D12 on a GeForce RTX 5070. The CPU trial used VirtIO 2D and Mesa software rendering. The host probe did not recognize the 2D window title, so it sent no keystrokes. The CPU result cannot establish which renderer is faster while typing.

Rain counted guest OpenGL swaps, including the final wait for pending work. The host looked for a change in the terminal before the next key, about 125 ms later. Late keys may still have appeared. In the typing run, the host observed 112.2 Rain updates per second. The median key response was 13.2 ms and the 95th percentile was 16.7 ms. The physical monitor ran at 60 Hz. Host clock corrections affected observed rates. In the third mixed run the host measured 109.9 updates per second using its normal clock and 115.9 on the raw clock. The guest clocks agreed to within a millisecond over that run.

In each mixed run the probe typed for 32 seconds, then tested Settings. All 90 tab changes and 30 resolution menu opens succeeded. The first run included screenshots, the other two did not. In the third run all 22 frames over 25 ms occurred before Settings opened. The guest had at least 112 MiB available across all the runs. Available Windows memory fell to about 0.5 GiB after the second mixed run. That can affect timing, though these samples do not isolate a single cause.

A separate instrumented run on an earlier development build found that 49 of 50 intervals longer than 25 ms overlapped repeated OpenGL probes. On the 0.6.4 candidate, ten visits to Graphics started no new probes. This diagnostic run averaged 119.94 FPS, with 115 frames in its slowest second. Bringing Home to the front still took a 35.4 ms frame. The earlier build also had a different Garrett renderer, so the two runs are not a controlled speed comparison.

Recalculate the table with the [frame analysis tool](../tests/cadence.py). It counts completions in every full one-second window, including intervals that cross two fixed seconds. The CSV files round each duration to the nearest microsecond. Rain scores the original measurements.

```sh
python3 tests/cadence.py docs/rain-0.6.4/*.csv
```

### Tor and peer transfers

All 48 ordinary visits over Tor loaded across the two builds. With the updated code the median wait for readable HTTPS text moved from 1.384 to 1.377 seconds. The median for onion text went from 3.705 to 3.483 seconds. Performance varied with the connection. With one direct neighbor, both waits were longer on the updated build.

All nine measured transfers of a 400,775-byte pack completed on the updated reader. The median with three providers improved from 2.707 to 2.343 seconds. The previous build was quicker with one and two providers. A separate relay setup timed out and succeeded on retry. [Test conditions, data and limitations](ordinary-first-live.md)

## Graphics on the 0.6.3 ISO

On December 31, 2026, two diskless BIOS guests ran one at a time under QEMU/KVM on WSL. Each had 1 GiB of RAM, four virtual CPUs, a 1280 × 800 desktop and no network adapter. We opened the bundled Agent Garrett 1.1.79 in local mode, MeshTor Web and Terminal, then ran `rain --minute --once`. The animation measured 1220 × 591 pixels. No model ran during either sample.

| Renderer | Mean FPS | 95th percentile frame | 99th percentile frame | Longest frame | Frames over 12.5 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| VirGL via D3D12 on GeForce RTX 5070 | 115.5 | 10.2 ms | 12.5 ms | 342.4 ms | 69 of 6,928 |
| Mesa llvmpipe on the CPU | 117.8 | 9.3 ms | 11.8 ms | 1,099.2 ms | 23 of 7,070 |

Both runs missed the 120 FPS pacing target. The numbers measure guest OpenGL swaps. They do not measure the physical display, input latency or every app's frame rate. Other VMs shared the host, and WSL stopped accepting new commands during the CPU trial. The guest still completed the run. With only one run per configuration and changing host load, these results cannot establish which renderer is faster.

## Earlier graphics and typing tests

The following trials used development builds between 0.6.2 and 0.6.3, including an experimental Garrett renderer. The [0.6.3 ISO](release-0.6.3.md) includes the verified Garrett 1.1.79 package. See [release checks](testing.md) for tests on the download.

A diskless QEMU/KVM guest with 1 GiB of RAM ran the Rain animation for 60 seconds alongside Agent Garrett and a terminal. The guest rendered Rain at 1220 × 591 on a 1280 × 800 desktop. It had no network adapter and ran no AI inference. The host sampled text changes and both animations for 42 seconds.

| Renderer | Host load | Mean guest FPS | 95th percentile frame | Longest frame | Rain updates/s observed by host | Keys visible within 125 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| VirGL, 4 virtual CPUs | Lighter | 115.6 | 14.7 ms | 36.4 ms | 84.4 | 331/331 |
| VirGL, 4 virtual CPUs | Busy | 109.5 | 16.5 ms | 104.7 ms | 79.9 | 327/331 |
| Mesa software, 2 virtual CPUs | Busy | 106.8 | 14.0 ms | 1,953.7 ms | 54.5 | 311/332 |

The guest counted OpenGL buffer swaps. The host sampled changes in the VM window and can miss updates. The physical monitor has its own refresh limit. Other VMs ran during parts of the busy tests. Different CPU allocations and host loads prevent a direct GPU versus CPU speed comparison. **All three runs missed the 120 FPS frame pacing target.** A key that missed the deadline may have appeared later.

In a separate test of Garrett’s Models screen, the host observed 114.4 updates per second at rest and 113.5 while typing in another window. All 47 text changes appeared, with a median delay of 10.3 ms.

## Peer-to-peer transfers over Tor

Five diskless pre-release VMs on one host joined an isolated Global test group over live Tor. Each had two virtual CPUs, 1,792 MiB of RAM and its own Tor client. Three readers requested the same signed 459,136-byte page at once. They cleared their copies between rounds. After three rounds, a second provider downloaded the page and shared it for three more rounds.

| Providers | Verified downloads | Median time to first text | Median time to complete | Slowest download |
| --- | ---: | ---: | ---: | ---: |
| One | 9/9 | 1.007 s | 11.941 s | 13.835 s |
| Two | 9/9 | 0.752 s | 2.639 s | 12.379 s |

The median fell by 77.9%. Each copy required 29 blocks. Together the three readers needed 87 blocks, exceeding one provider’s allowance of 72 blocks per ten seconds. The second provider took 4.857 seconds to get its own copy before sharing. The table excludes that one-time setup. Two downloads with two providers still took over 12 seconds.

These timings cover a shared page under simultaneous demand. Ordinary web pages use the browser’s own Tor connection.

## Website subscriptions

Four pre-release VMs tested a 511,442-byte pack over Tor. All nine subscriptions completed. Median times from confirmation to the Open button were 2.968 s with one provider, 2.486 s with two and 2.545 s with three. Each group had three attempts. One-time setup cost about 630 KB per reader.

On a participating onion site with the pack already available, the median page load fell from 9.939 s to 3.455 s. Median reader traffic fell from 656,818 to 48,014 bytes. Those figures exclude setup. Starting a fresh subscription for one visit used more total data than a single direct visit. All 17 prepared visits that started succeeded. Two more planned visits never started. Ordinary web visits showed no reliable speedup. [Full measurements and methods](first-visit-live.md) · [Test data](first-visit.csv)

## Earlier peer discovery and website image tests

- **Discovery** — Across six fresh guests per build, median time from the start of the desktop test to the first Global peer fell from 19.70 to 14.83 seconds. Boot time is excluded.
- **Image reuse** — On a participating onion site, two readers made three visits each. Total traffic at the readers fell from 3,413,776 to 1,263,814 bytes, a 63.0% reduction including both initial image downloads. The first visit with setup used more data than a typical visit to the original site. Savings came from reuse.
- **Ordinary browsing** — Across 12 ordinary HTTPS and onion visits per build, traffic rose from 16.49 to 16.76 MB. These sites used no peer-supplied images.
