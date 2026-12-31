# MeshTor OS benchmarks

[All guides](README.md) · [Released image and earlier tests](testing.md)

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
