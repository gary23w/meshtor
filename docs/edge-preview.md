# MeshTor OS 0.6.0 Edge

Edge was the final test build for MeshTor OS 0.6.0. It builds on [Swift](swift-preview.md). The [unsigned release ISO](https://github.com/gary23w/meshtor/releases/download/v0.6.0/meshtor-os-0.6.0-amd64.iso) contains exactly the same bytes. Boot the new ISO in a fresh VM to try it. A running live session keeps its original desktop and browser. Keep a copy of anything you need from a live session before shutting down.

## How the desktop draws

The desktop uses Xorg, Openbox, tint2 and a native GTK 3 launcher. The shell does not need GNOME, MATE or a separate compositing window manager. XComposite keeps obscured window contents available so dragging a window does not depend on every underlying app repainting in time.

- Home and Shortcuts keep their widgets while you work. Changes to the theme, text size, contrast or display layout invalidate the cached screens. The launcher refreshes the network labels when you return. It discards project forms, searches and verification controls on navigation.
- Native text editing is immediate. A 135 ms pause groups rapid changes to the app results grid. Additional rows appear in small batches so typing and clicks take priority. Enter uses the current query. Browser tabs share a single stylesheet and a single background check for the Internet’s web permission. A tab created during a check waits for a fresh decision. Each site still gets a separate lease and ephemeral WebKit context.
- In **Settings → Graphics**, check what the guest actually sees. At login a bounded local check requires an accessible render node, direct rendering and an accelerated renderer. It retains only a flag in the session. Without a successful check Web uses software. On supported hardware [WebKit can composite on demand](https://webkitgtk.org/reference/webkit2gtk/stable/enum.HardwareAccelerationPolicy.html). The account view stays on software. WebGL, WebGPU and WebRTC remain blocked. A different renderer can still affect timing and drawing characteristics.
- On a Linux host with a working GL stack and KVM, try `python3 tools/live_pair.py --single --virgl PATH_TO_ISO`. A [VirGL device](https://www.qemu.org/docs/master/system/devices/virtio/virtio-gpu.html) needs a corresponding GL display backend. The standard launcher uses 2D. Skip `--virgl` on an incompatible host. To diagnose a graphics problem in a running guest, try `MESHTOR_SOFTWARE_RENDERING=1 web`.

## Agent Garrett

Use the silhouette in the taskbar and select **Open Garrett**. In the app choose Garrett sign-in. The dedicated account window starts with a compact layout for the provider’s real email form. Enter your email, then the code from your email in the same window. Verify the permissions before approving. A code is private. Never paste it into chat.

**Full page** loads Garrett’s original styling. **Simple view** avoids waiting for external stylesheets. **Restart sign-in** starts from the validated initial address in a fresh session. Switching layouts or restarting clears the current form and cookies. If the authorization has expired, start a new sign-in from Garrett. MeshTor never resends a form automatically.

The window checks whether WebKit actually laid out a form, code prompt, challenge or other content. A local, isolated check reports only a category to the UI. Empty responses, connection errors and provider restrictions have separate guidance. A loaded form cannot establish that a provider will accept an account. Only a successful return from the local app is reported as signed in.

Garrett sign-in identifies you to the service. The route is restricted to the selected provider and its verification endpoints. The OS checks the callback path, state and issuer where applicable. The Garrett application handles PKCE and the token exchange. A provider can reject a Tor exit or an embedded browser. See [Cloudflare’s browser support guidance](https://developers.cloudflare.com/cloudflare-challenges/reference/supported-browsers/). There is no direct network fallback or automatic exit rotation. **Local mode** with your own local model requires no Cloudflare account. Selecting Cloudflare as a remote model provider starts its separate authorization flow.

## Browser startup and recovery

When you explicitly submit a public HTTPS site, WebKit starts the site process and local SOCKS handshake while Arti prepares the requested Tor stream. The first matching host and port can claim that stream once. A different destination cannot claim it. The gateway waits for the stream before acknowledging SOCKS. Editing the address, opening a blank tab or browsing the library does not start a connection to the site.

Onion services and confirmed retries still wait for a confirmed stream before starting WebKit’s connection timer. A stalled first onion rendezvous gets a 20 second slice of the same 45 second total budget. The gateway drops its first attempt before one sequential retry on the same isolated client. No parallel circuits are raced. The retry runs before handing off any browser data. Account flows use a separate route. Closing a lease or changing Internets cancels its work. Websites use the local Tor client even with zero peers. A peer does not act as a web exit.

## Live Tor results

Each round used two fresh diskless QEMU guests with 1,664 MiB and two virtual CPUs each. Each guest ran its own Arti client. The browser used normal page settings with images and scripts enabled. We timed the actual MeshTor Web address action, the first visible text or usable search control, WebKit completion and the guest network counters. The paired guests opened the same pages in reverse order. The first public HTTPS visit was Debian in guest one and the Tor Project in guest two. Guest two visited onion sites first. The first-public-HTTPS metric therefore measures a first visit per site, with two different startup conditions.

The [probe](../tests/web_launch.py) sampled the layout in an isolated test world. It required at least 40 characters in the viewport, a usable DuckDuckGo input, or a visible search result link. Readable time is a layout measurement. It can precede physical display. The 52 second completion cutoff and site checks were the same for both versions. Completion medians use only successful completions. Readable medians include all visits reaching that milestone. Missing milestones remain empty in the [raw records](edge-web.csv).

Byte counts include traffic in both directions on the guest interface, including Tor overhead and background mesh activity during the visits. They include failed visits. Separate Tor checks, discovery time and traffic outside the measurement windows are excluded from page totals. Bytes to readable are medians. Total traffic uses decimal units. A timeout can reduce total bytes by cutting off a download. A slow previous load can contribute bytes to the next visit. No packet captures, exit or peer addresses, account details, cookies or page bodies are in the records.

Use `python3 -B tests/swift_report.py --edge` to validate and summarize all rounds. These are small, successive samples on changing circuits. They cannot isolate the effect of any one change or show that adding peers speeds up public websites.

### Same size and peer count

Swift ran on four guests in two pairs. Edge used the same setup. One Edge pair had no peer after 190 seconds, although both guests could browse over Tor. A third fresh pair restored the one-peer comparison. The table below uses only the four guests in each version that held one peer for all visits. The next table retains the unpaired results too.

| Visits | Build | Readable | Complete | To readable | To complete | Bytes to readable | Total RX + TX |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First public HTTPS | Swift | 4/4 | 4/4 | 1.939 s | 5.098 s | 28.6 kB | 7.944 MB |
| First public HTTPS | Edge | 4/4 | 4/4 | 1.658 s | 5.446 s | 25.3 kB | 8.327 MB |
| Public HTTPS | Swift | 8/8 | 8/8 | 1.486 s | 6.055 s | 25.0 kB | 15.832 MB |
| Public HTTPS | Edge | 8/8 | 8/8 | 1.658 s | 5.446 s | 26.0 kB | 16.212 MB |
| All onion | Swift | 14/16 | 12/16 | 4.309 s | 4.545 s | 74.7 kB | 14.019 MB |
| All onion | Edge | 16/16 | 12/16 | 3.949 s | 4.795 s | 70.2 kB | 9.135 MB |
| All pages | Swift | 22/24 | 20/24 | 3.671 s | 5.223 s | 52.4 kB | 29.851 MB |
| All pages | Edge | 24/24 | 20/24 | 3.370 s | 5.054 s | 63.5 kB | 25.347 MB |

On these paired guests the first public HTTPS visit became readable 0.28 seconds sooner at the median. Its full completion was 0.35 seconds slower. Across both public HTTPS sites median readability was slower while full completion was faster. All 24 Edge visits showed content, up from 22. Both sets had 20 full completions. The shift from completely blank pages to readable partial pages matters for users waiting on large sites.

### All timings, including the failed peer rendezvous

| Visits | Build | Readable | Complete | To readable | To complete | Bytes to readable | Total RX + TX |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First public HTTPS | Edge first four VMs | 4/4 | 4/4 | 1.424 s | 5.193 s | 25.6 kB | 8.346 MB |
| Public HTTPS | Edge first four VMs | 8/8 | 8/8 | 1.399 s | 5.574 s | 25.6 kB | 16.561 MB |
| All onion | Edge first four VMs | 16/16 | 13/16 | 4.311 s | 6.020 s | 64.5 kB | 12.292 MB |
| All pages | Edge first four VMs | 24/24 | 21/24 | 3.146 s | 5.853 s | 61.5 kB | 28.853 MB |
| All pages | Edge no peer | 12/12 | 11/12 | 3.399 s | 6.694 s | 53.1 kB | 14.811 MB |
| First public HTTPS | Edge all six VMs | 6/6 | 6/6 | 1.480 s | 5.446 s | 25.2 kB | 12.259 MB |
| Public HTTPS | Edge all six VMs | 12/12 | 12/12 | 1.433 s | 5.724 s | 25.3 kB | 24.427 MB |
| All onion | Edge all six VMs | 24/24 | 19/24 | 4.199 s | 6.020 s | 65.5 kB | 15.731 MB |
| All pages | Edge all six VMs | 36/36 | 31/36 | 3.370 s | 5.853 s | 61.5 kB | 40.158 MB |

The first four Edge guests completed 21 of 24 visits. All ten page-test VMs returned a positive Tor check. The extra pair is included in the six-guest totals. Compare raw byte totals only across equal visit counts.

### Where loading still stalls

| Visits | Build | Readable | Complete | To readable | To complete | Bytes to readable | Total RX + TX |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tor Project onion | Swift | 2/4 | 2/4 | 43.483 s | 48.570 s | 78.0 kB | 2.905 MB |
| Tor Project onion | Edge | 6/6 | 6/6 | 3.347 s | 8.925 s | 61.5 kB | 8.182 MB |
| DuckDuckGo onion | Swift | 8/8 | 8/8 | 3.745 s | 4.221 s | 75.8 kB | 0.650 MB |
| DuckDuckGo onion | Edge | 12/12 | 12/12 | 3.916 s | 4.425 s | 76.5 kB | 0.955 MB |
| Debian onion | Swift | 4/4 | 2/4 | 8.605 s | 30.834 s | 51.9 kB | 10.464 MB |
| Debian onion | Edge | 6/6 | 1/6 | 14.336 s | 49.450 s | 61.4 kB | 6.594 MB |

All five missed completions on Edge were Debian’s onion homepage. The page showed text on all six visits, but five still had outstanding resources at 52 seconds. The smaller byte count for incomplete pages does not demonstrate a bandwidth saving. The Tor Project onion site reached readable content and completed on all six visits. All six DuckDuckGo onion forms and six separate results pages were usable.

Images remain enabled by default. For a slow image-heavy page, save any unfinished form first and use **Ctrl+I** to change image loading in the tab. This starts a new load. Use **Esc** to stop an ongoing load.

### Separate image-loading check

Two more fresh Edge guests on live Tor used zero peers and opposite visit orders for the Debian onion mirror. Each visit used a fresh site context with scripts enabled. Both Tor checks passed. This follow-up allowed up to 100 seconds for page completion while retaining the 45 second connection budget. These visits are outside the main results.

| Guest and order | Images | Readable | Completion | RX bytes | TX bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 first | On | — | Connection timed out at 45.01 s | 50,299 | 31,304 |
| 1 second | Off | 5.99 s | 14.63 s | 64,398 | 25,180 |
| 2 first | Off | 10.68 s | 16.78 s | 80,560 | 38,185 |
| 2 second | On | 10.41 s | 42.07 s | 2,456,866 | 174,452 |

Guest two transferred 119 kB without pictures versus 2.63 MB with pictures. Text arrived at similar times. This small test gives a reason to try the existing images toggle on a slow connection. It cannot establish that pictures caused the failed first connection.

## Desktop tests

The [input test](../tests/display_input.py) sends host key and mouse events to the GTK QEMU window on a private Xvfb display. It samples small regions of the host framebuffer approximately every two milliseconds and records the first substantial pixel change. Each run used 12 navigation clicks and 16 alternating insert and delete events per field on a 1280 × 800 guest, 3 GiB, three virtual CPUs, KVM, VirtIO keyboard and tablet. The graphics probe ran in a disposable guest without a network adapter. These measurements include QEMU presentation on Xvfb. The Windows compositor, physical keyboard, display scanout and a live website’s script workload are outside the test.

The ordinary 2D VM reported software rendering. The 3D experiment used a VirGL guest and a host Mesa D3D12 renderer on the NVIDIA GPU. The [guest probe](../tests/display_vm.py) checked direct rendering and the Xorg acceleration log, the WebKit policy, sandbox and WebGL settings, then opened a local test document. A capability flag alone cannot show that every frame used the GPU.

The [individual event timings](edge-input.csv) include an intermediate build. Its 65 ms results-grid delay allowed expensive grid updates to overlap typing. The final build groups edits for 135 ms and yields between batches of application rows. These are input-to-pixel timings. Waiting for a filtered list to settle takes longer than seeing a character in the field.

Each cell shows median / worst observed milliseconds. All 360 actions across the three builds produced a measurable pixel change. The table shows the original and final builds.

| Guest and display | Navigation | Launcher text | Address bar | Terminal |
| --- | ---: | ---: | ---: | ---: |
| Swift 2D | 46.75 / 54.4 | 5.10 / 12.7 | 5.30 / 5.6 | 5.10 / 7.2 |
| Edge 2D | 35.10 / 49.7 | 5.30 / 7.6 | 5.50 / 7.3 | 5.15 / 7.6 |
| Swift VirGL | 188.50 / 213.8 | 33.35 / 261.5 | 14.10 / 15.7 | 10.30 / 12.1 |
| Edge VirGL | 182.80 / 215.9 | 23.40 / 354.2 | 16.25 / 18.8 | 11.55 / 13.6 |

On the standard 2D path typical navigation improved by 25%. The maximum launcher latency fell from 21.4 ms in the intermediate test to 7.6 ms. Typical per-key timings for the terminal and address bar changed by less than a millisecond. The VirGL test still showed a 354 ms launcher outlier and slower presentation overall. For this WSLg system, keep the 2D path. The experiment cannot establish a general result for Linux machines with native GPU drivers.

## Checks and limits

The clean ISO was assembled locally by applying the updated release binary and desktop sources to the verified Swift base. The kernel, initramfs, Debian packages, firewall, boot menu and pinned Agent Garrett 1.1.78 payload matched the base. The clean system image was compared with the source and checked for test keys, test serial access and guest probes. The network trials used disposable instrumented copies. No personal guest was used for measurements.

- Garrett’s default sign-in form rendered over Tor in two fresh guests. The final window displayed the styled email field and a visible submit button. Cloudflare’s separate form and verification widget also loaded. A local fixture verified the empty-response warning and both callback paths. Garrett’s local profile test succeeded. No hosted form was submitted, no email was sent and no hosted token exchange or provider acceptance was verified.
- A local GTK check exercised launcher pages, repeated theme changes, layout invalidation, searching and six tabs. Both themes gave **Open Garrett** and **Stop control** font weight 400. Stop control uses a separate outlined style.
- In a separate live privacy run, one guest completed the checks. Its partner failed to load the initial Tor check before document commit. Another live guest with zero peers passed the privacy suite, including a deliberately broken proxy followed by manual Reload, a fresh isolated site context, an HTTPS redirect, denied off-scope routes and closure of the old stream on a network change. A separate pair did not establish a peer link within 190 seconds and exited before those controls ran. Peer discovery remains intermittent in these private test networks.
- All 376 Rust and 115 Python tests passed locally. The final ISO booted without a network adapter, showed the launcher and opened Garrett’s local dashboard with Cloudflare disconnected. The sampled background region during a terminal drag matched the settled frame both at the stop and 100 ms later. Physical devices and a new encrypted-disk installation were outside this pass.

### Release image

The test image `meshtor-os-0.6.0-edge-amd64.iso` was published as `meshtor-os-0.6.0-amd64.iso`. It is 1,088,464,896 bytes. Its SHA-256 is `fb594001fa4d8105e5ff2db6ce7e8d57378c73abdb90931a20b40bd5c60b538d`. Verify it against `SHA256SUMS` in the same directory. A checksum detects a different file. It is not a publisher signature.
