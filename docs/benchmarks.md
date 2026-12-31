# MeshTor OS preview benchmarks

[All guides](README.md) · [Released image and earlier tests](testing.md)

These December 31, 2026 tests used development builds based on MeshTor OS 0.6.2. The [released ISO](https://github.com/gary23w/meshtor/releases/tag/v0.6.2) predates these changes.

## Graphics and typing

A diskless QEMU/KVM guest with 1 GiB of RAM ran the Rain animation for 60 seconds alongside Agent Garrett and a terminal. The guest rendered Rain at 1220 × 591 on a 1280 × 800 desktop. It had no network adapter and ran no AI inference. The host sampled text changes and both animations for 42 seconds.

| Renderer | Host load | Mean guest FPS | 95th percentile frame | Longest frame | Rain updates/s observed by host | Keys visible within 125 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| VirGL, 4 virtual CPUs | Lighter | 115.6 | 14.7 ms | 36.4 ms | 84.4 | 331/331 |
| VirGL, 4 virtual CPUs | Busy | 109.5 | 16.5 ms | 104.7 ms | 79.9 | 327/331 |
| Mesa software, 2 virtual CPUs | Busy | 106.8 | 14.0 ms | 1,953.7 ms | 54.5 | 311/332 |

The guest counted OpenGL buffer swaps. The host sampled changes in the VM window and can miss updates. The physical monitor has its own refresh limit. Other VMs ran during parts of the busy tests. Different CPU allocations and host loads prevent a direct GPU versus CPU speed comparison. **All three runs missed the 120 FPS frame pacing target.** A key that missed the deadline may have appeared later.

In a separate test of Garrett’s Models screen, the host observed 114.4 updates per second at rest and 113.5 while typing in another window. All 47 text changes appeared, with a median delay of 10.3 ms.

## Peer-to-peer transfers over Tor

Five diskless VMs on one host joined an isolated Global test group over live Tor. Each had two virtual CPUs, 1,792 MiB of RAM and its own Tor client. Three readers requested the same signed 459,136-byte page at once. They cleared their copies between rounds. After three rounds, a second provider downloaded the page and shared it for three more rounds.

| Providers | Verified downloads | Median time to first text | Median time to complete | Slowest download |
| --- | ---: | ---: | ---: | ---: |
| One | 9/9 | 1.007 s | 11.941 s | 13.835 s |
| Two | 9/9 | 0.752 s | 2.639 s | 12.379 s |

The median fell by 77.9%. Each copy required 29 blocks. Together the three readers needed 87 blocks, exceeding one provider’s allowance of 72 blocks per ten seconds. The second provider took 4.857 seconds to get its own copy before sharing. The table excludes that one-time setup. Two downloads with two providers still took over 12 seconds.

These timings cover a shared page under simultaneous demand. Ordinary web pages use the browser’s own Tor connection.

## Peer discovery and website images

- **Discovery** — Across six fresh guests per build, median time from the start of the desktop test to the first Global peer fell from 19.70 to 14.83 seconds. Boot time is excluded.
- **Image reuse** — On a participating onion site, two readers made three visits each. Total traffic at the readers fell from 3,413,776 to 1,263,814 bytes, a 63.0% reduction including both initial image downloads. The first visit with setup used more data than a typical visit to the original site. Savings came from reuse.
- **Ordinary browsing** — Across 12 ordinary HTTPS and onion visits per build, traffic rose from 16.49 to 16.76 MB. These sites used no peer-supplied images.
