# MeshTor OS 0.6.0 Pulse

Pulse is an unsigned x86-64 development preview from December 30, 2026. The [release download in the README](../README.md) still points to 0.5.0. The live desktop opens automatically as `user`. Installed systems prompt for disk unlock and a separate local login.

## Try it

- Press **Ctrl+K** in Home to search apps and **Ctrl+L** to open the address bar. Typing in the address bar does not start a connection. An older navigation becoming ready leaves a newly edited address alone.
- On an encrypted installation, use **Settings → Accounts** to change your own password. Administrators can create a standard Linux login there. The same menu opens with `accounts`. Save your work and use **Settings → Sign out** before the next person signs in.
- From a user-created Tor Internet, choose **Publish files**. Recipients choose **Get verified files**. When the publisher revises a collection, **Update changed blocks** rechecks reusable blocks locally and fetches missing data. **Share verified files** is a separate choice.
- Press **Ctrl+G** in Home for Agent Garrett. The bundled [Linux harness 1.1.78](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.78) uses the existing permission prompts. A Garrett account is separate from a Linux login. Sending prompts or files to an online service can identify you. See [the desktop and editor guide](daily-desktop.md).

## What changes when you sign in

The installer leaves Linux `agetty`, `login` and PAM responsible for authentication. The banner shows the boot mode and tells first-time owners how to sign in. No login list, mesh credential, HMAC secret or cloud sign-in is required. The account tool asks sudo to authorize creation, makes a locked standard account and private home, then runs `passwd` on the terminal. MeshTor never reads the new account's password. Cancelling password setup can leave a locked account. An administrator can complete setup with `sudo passwd USERNAME` after confirming the name and service configuration. There is no hardware-key enrollment in this build.

Each installed profile has a home with mode 0700 and an Internet directory service that runs as that user. The service inherits the live portal's sandbox. Installed firewall rules restrict loopback TCP port 9173 to active desktop UIDs. The active user manager owns the portal lifetime. The portal requests both transport services, which systemd stops when no longer needed. The live image keeps its boot-time services. This design targets one local graphical session at a time. Additional simultaneous logins, SSH sessions, lingering user managers or administrator changes can keep services active. See [systemd unit dependencies](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html).

Screen lock keeps the session running. Sign-out does not lock the disk. Users share the disk passphrase, system software and boot mode. Administrators can access all homes. Applications running under your account can read your files. Sharing a machine or signing into the same website can still link sessions. Power off to lock the disk. The EFI and boot partitions remain readable. This build does not migrate older installations. Installing again erases the selected disk.

## Live Tor results

The [page measurements](pulse-web.csv) cover two and three fresh QEMU/KVM guests per stage. Each guest used a separate Tor client. A disposable private Internet gave the pair one direct peer each and the trio two each. Every measured page recorded the expected count. A separate four-guest test exercised the Global discovery algorithm with an isolated test label. Its credentials and all test programs were excluded from the clean ISO.

Each guest visited Debian and the Tor Project over HTTPS and their onion services. The second guest reversed the order. Each run included a separate check of the Tor Project's IsTor result. The browser used its regular page defaults, with scripts and images enabled. The test sampled visible document text and verified the destination and expected content at completion. The 52-second deadline belongs to the benchmark. A page can be readable while images are still arriving.

| Stage | Readable | Complete | Median to readable | Median to complete | All RX + TX |
| --- | ---: | ---: | ---: | ---: | ---: |
| Atlas | 17/20 | 16/20 | 2.813 s | 8.195 s | 32,572,232 B |
| Confirm first stream for all sites | 20/20 | 17/20 | 3.187 s | 8.011 s | 34,429,004 B |
| Pulse | 19/20 | 17/20 | 2.785 s | 7.835 s | 35,764,350 B |

| Destination | Readable before → after | Complete before → after | Median to readable before → after | Traffic before → after |
| --- | ---: | ---: | ---: | ---: |
| HTTPS | 10 → 9 | 10 → 9 | 1.577 → 1.517 s | 19,829,994 → 18,446,622 B |
| Onion | 7 → 10 | 6 → 8 | 3.973 → 6.364 s | 12,742,238 → 17,317,728 B |
| Tor Project onion alone | 4 → 5 | 4 → 5 | 3.521 → 2.785 s | 5,429,988 → 6,835,903 B |
| Debian onion alone | 3 → 5 | 2 → 3 | 10.208 → 13.068 s | 7,312,250 → 10,481,825 B |

Each median uses only visits that reached that milestone. Byte totals include unfinished attempts and Tor and mesh overhead during each measurement interval. Traffic outside those intervals and the separate Tor checks are excluded. The median traffic to readable content was 42,804 B before and 55,663 B after. More pages reached the text milestone, but total bandwidth increased. Two Pulse Debian onion pages had readable content and were still transferring at the cutoff. One Tor Project HTTPS visit failed before displaying text. The Tor checks returned positive results on 5/5, 4/5 and 5/5 visits respectively. The failed intermediate check yielded no positive result.

In Pulse, one-peer guests reached readable content on 8/8 visits in a median 2.489 s. Two-peer guests reached it on 11/12 in 3.629 s. The small samples used different circuits and sites. The host also stalled during part of the three-guest run. These results cannot isolate the effect of peer count, demonstrate a universal speedup or establish a reliable population failure rate. Regular sites use the visitor's own Tor connection. Other MeshTor users never receive the URL or act as web exits in this path.

WebKit starts creating its isolated renderer while Tor prepares the submitted destination. An onion navigation waits for a confirmed stream before the browser starts its proxy negotiation. For the site's own public HTTPS connection, the TLS handshake can overlap the exit connection. One transport timeout can be retried before request data is handed over. Once handed over, the browser must handle any failure. There is no automatic form replay or direct-network fallback.

Reproduce the summaries with `python3 -B tests/pulse_report.py`. The [guest page test](../tests/web_launch.py) emits numeric timings, errors, counts and interface byte counters. The [guest setup](../tests/peer_web_overlay.sh) is for disposable media only. Keep the fixture out of public builds.

## Shared files and discovery

A signed collection can carry up to 64 files totaling 8 MiB. Plain text, CSS and Markdown are capped at 512 KiB each, HTML at 64 KiB. Image and reader limits still apply. Larger collections place the manifest after the payload, so a short edit near the end need not move every block. Older readers can reject collections using the new layout or larger limits. Use matching Pulse builds for these tests.

The recipient ranks providers by observed verified throughput and outstanding work. The window holds eight 24 KiB blocks, with up to three providers. Small remainders use one provider. A slow or disconnected supplier can be replaced. There are at most three attempts per missing block. After a pause, resuming is explicit. Nothing is fetched simply because a new index arrived.

Only blocks from a completed, unexpired revision of the same Internet qualify for reuse. Blocks are matched by length and SHA-256 digest, then rechecked after consent. Unaccepted matches expire with the old revision. Clearing, switching Internets or withdrawing a collection drops retained content. A revision never inherits the recipient's sharing choice. The publisher's signature authenticates the manifest. It cannot tell you whether the published material is safe. The provider sees which blocks a recipient requests and may infer which blocks they already have. This is intended for public files in that Internet. Keep private messages, login data, cookies and personal browsing history out of collections.

| Live private Internet trial | Received | Sent | Elapsed |
| --- | ---: | ---: | ---: |
| First fetch of a 2,359,397-byte signed collection | 3,485,366 B | 208,384 B | 13.075 s |
| One changed document, 2,359,296 bytes reused | 1,240 B | 698 B | 0.410 s |
| Browser reading five files from two providers | 591,652 B | 36,454 B | 2.260 s |

The [update fixture](../tests/delta_vm.py) uses a synthetic package and short document. Traffic starts at the reader's explicit sync, after the signed index arrived. The 101-byte remainder is deliberately favorable. Larger edits can invalidate many more blocks. The [three-guest test](../tests/atlas_vm.py) exercised the browser, local links, document search, archive hash, sharing and clearing. No synthetic package was installed.

In the [discovery measurements](pulse-discovery.csv), four guests using automatic discovery over live Tor saw their first links 32.6–36.2 seconds after boot. All four reported three direct peers by 44.3 seconds and held those links for the eight-second check. One additional private pair failed to connect within 190 seconds during host contention. A fresh pair joined in 10.4–11.2 seconds from the start of its check. Joining is not guaranteed.

Run `python3 -B tests/mesh_scale.py` for a separate deterministic model. It reads the connection limits from the Rust source. In the 10,000-node run, the largest component after arrivals contained 9,997 nodes. Ten rounds of 10% churn left a connected model. Cutting cross-partition links produced two 5,000-node components. Broad contact sampling reconnected them. With only two fixed entry points, just 34 nodes formed a component. No modeled node exceeded eight neighbors. The model assumes reachable contacts and exact degree information. It does not measure Tor latency, publication success, malicious peers or capacity on the public network.

## Desktop response

The launcher now caches the wireframe drawing at the current size and colour. Repeated searches with identical results skip a widget rebuild. Window resizing draws an outline, minimization skips animation and the workspace indicator lasts 200 ms. The browser avoids rewriting unchanged tab titles and settings. The [VM helper](../tools/live_pair.py) uses VirtIO input devices and a private temporary copy on Linux for a Windows-hosted ISO. Its single-window mode uses native pixels.

We sent synthetic keys through an isolated X11 server into QEMU GTK, then timed the first changed pixels in the window. There were 12 keys per control, 150 ms apart, and two QEMU pointer clicks. Both guests used KVM, a virtual display, three vCPUs, 3 GiB of memory, no network adapter and Linux storage. Atlas used the old input devices and scale-to-fit. Pulse used VirtIO keyboard and tablet at native size. These are local test-window measurements. They exclude the physical keyboard, monitor and Windows mirroring. Other screen changes can move the first-pixel result. The storage change needs separate measurement on a Windows host.

| Control | Atlas median | Pulse median | Pulse maximum |
| --- | ---: | ---: | ---: |
| Launcher search | 9.5 ms | 8 ms | 15 ms |
| Terminal | 8 ms | 8 ms | 268 ms |
| Address bar | 8 ms | 7.5 ms | 8 ms |
| Page menu open and dismiss | 48.5 ms | 41 ms | 48 ms |

The [input samples](pulse-input.csv) include the terminal outlier. A separate two-vCPU test during VM startup also showed stalls. A short median does not establish that all input lag is gone.

With the other guests shut down, a repeat on the final media recorded 36 keys per control. The medians for launcher, terminal and address bar were 8 ms, 8 ms, 7.5 ms respectively. The largest value across those 108 samples was 28 ms.

## Validation and limitations

The browser control suite passed on two meshed guests, including strict script settings, ephemeral sandboxed contexts, viewport checks, storage reset, blocked destinations, redirects, manual retry, revocation and closing the old stream. An earlier solo run stopped on a Tor check failure. The first attempt to start the privacy pair also exposed a missing disposable test fixture. It was added to the test overlay and excluded from the deliverable.

The local Garrett test exercised a temporary local login, the plugin, desktop window controls, Neovim edits, tab operations, page reading, link following and refusal after permission changes. No hosted login, real account or model call was used. The Linux archive matched the published SHA-256 digest `e9d5a896f0b1ba579f1fa0747c7e4bdda64c38a8d530eecb361e23d172721211`.

The ISO was assembled from the Atlas Debian filesystem, with the new Rust gateway, operating system files, regenerated layouts and Garrett package. A separate extraction matched the embedded boot menu, browser, account tools, scripts, firewall, package inventory and gateway. Tests used disposable VMs. There was no physical hardware or hardware-key test, independent audit or release signing.

Two encrypted installation paths were exercised in VMs, one with offline LAN selected and one configured for private networks with no adapter. The final installation used a new 14 GiB virtual disk. We powered down, removed the ISO, unlocked the disk, signed in as the owner, created a standard account and switched to it. The old portal was inactive, the new one answered on loopback, the transport process changed, the firewall stayed active and listing the owner's home returned permission denied. The account handoff check did not measure network anonymity.

The clean local image is `meshtor-os-0.6.0-pulse-amd64.iso`, 1,088,356,352 bytes. Its SHA-256 digest is `6342b158d65e09dd61c522403348abe90d83e0d887830894208a7be4eed0a950`. Use the checksum to detect a damaged copy. There is no signing key embedded in the image.
