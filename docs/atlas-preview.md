# MeshTor OS 0.6.0 Atlas preview

This local x86-64 preview reuses the reading image's Debian packages, kernel, initramfs, boot modes and installer. The desktop changes use existing GTK, Openbox, wmctrl and tint2 packages. MeshTor Web remains WebKitGTK. The current public release is still 0.5.0. This preview is unsigned and has no independent security audit.

The local image `meshtor-os-0.6.0-atlas-amd64.iso` is 1,088,294,912 bytes. Its SHA-256 is below. A checksum identifies these bytes and does not authenticate the publisher.

```text
0835092e2c16e47c5d045f37eff1c0cf67649f2e23981b7f22e47bd32afa5024
```

## Running the desktop

![MeshTor Home in 0rcus, showing a Tor connection, app launcher and three workspaces](atlas-home.png)

The [Standard theme](atlas-standard.png) uses the same controls. Both screenshots are from the final uninstrumented image booted alone. It showed Tor ready with zero direct peers. The multi-guest measurements below used separate, isolated test groups. The final guest switched from 0rcus to Standard and back, then returned application search results.

| Shortcut | What it does |
| --- | --- |
| Super+Space | Bring back Home on the current workspace |
| Ctrl+K in Home | Search installed apps, workspace names and settings. Enter opens the first match |
| Super+F1, F2, F3 | Switch to Browse, Build or Play |
| Super+Left, Super+Right | Tile the focused window on either side |
| Super+Up, Super+Down | Toggle maximization or minimize |
| Super+B, Super+E, Ctrl+Alt+T | Focus the browser address, open Files or open a terminal |

The panel groups open windows by workspace and pins Home, Web, Files, Terminal and Geany. A workspace organizes windows. It shares the login, storage, Tor gateway and selected Internet. Use **Settings** to switch between 0rcus and Standard, enable high contrast or enlarge text. Search indexes installed applications on a worker and populates the results in batches of 12. It makes no remote queries. Window thumbnails stay off.

## Sharing a site, manual or package

1. In **Internets**, create or enter a Tor Internet that you own. Go to its front page and select **Publish files**. Global and Offline LAN do not offer collections.
2. Choose up to 24 files with simple, distinct names and a combined size of at most 2 MiB. Select only material you are entitled to share. Check image metadata, embedded credentials, filenames and document contents. The whole collection is available to members for up to an hour. They can keep anything they receive.
3. For a small site, use `index.html` and link to pages or static PNGs by filename, without directories. HTML is limited to 64 KiB per file. Markdown, CSS and text files are limited to 256 KiB each. PNG dimensions are capped at 2048 by 2048 and the collection is limited to 8,388,608 pixels. The reader converts selected HTML to text, headings, local buttons and images. No publisher scripts, forms, frames, remote images or external links run in the portal. CSS is displayed as source. Ordinary websites still open normally via Tor.
4. Other members choose **Get verified files**. The whole collection is fetched, then search, navigation and re-reading are local. The provider can observe a request for this collection, the peer identifier on that connection and timing. Other members see the title and index metadata, even without downloading. **Share verified files** is independent and off by default. **Stop sharing** keeps a local copy. **Clear files** drops it. Closing the tab leaves the service running.
5. The publisher can **Withdraw** or replace the collection. A connected member learns about it at the next successful signed refresh. Withdrawal cannot retract copies. Switching Internets or changing web permission clears local collection state and invalidates old controls. A previously delivered copy may remain on a disconnected member until expiry. Files stay in service memory unless separately saved or installed. This provides no guarantee of secure memory erasure.

### Verifying Debian software

Select **Software → Shared apps** or run `apps --shared`. This requires the installed owner or an Owner live session, a complete collection and web access via Tor. Review the selected file and SHA-256. After permission, APT must refresh the restricted trixie, trixie-updates and trixie-security sources using Debian's archive keyring. Package name, architecture, candidate version, byte length and digest must match the catalog. See [Debian archive authentication](https://manpages.debian.org/trixie/apt/apt-secure.8.en.html).

The installer reads a bounded regular file without following symlinks and uses the resulting bytes as a private snapshot. Only after the independent catalog check does APT simulate installation. Review the dependency plan and explicitly approve it. Removal is disabled. Debian packages can execute code as root. The owner signature alone cannot authorize an installation. Custom binaries, oversized packages and stale versions are outside this path. Catalog refreshes and dependency downloads can cost more bandwidth than the shared package saves. Installations on a live session disappear at shutdown.

## What changes as the mesh grows

Global starts with two rotating public rendezvous addresses. They are untrusted and return an ephemeral onion address. These volunteers can be unavailable or dishonest. They receive no private Internet invitation, collection index, browsing request or chat message via discovery. The client checks the peer's identity on its encrypted connection. A contact learned from a peer must match its expected identity. This does not certify who operates the peer.

- Global stops seeking additional neighbors at four direct links and accepts up to eight. It resumes discovery after a loss below four. A full participant can offer up to three available Global neighbors after an authenticated handshake. The receiver follows only one level of referrals from a discovery dial. It ignores private and offline referrals, limits the queue to 20 suggestions and spaces launches at least 750 ms apart with a six-second per-address cooldown. A reported neighbor count is an untrusted scheduling hint.
- Connection changes are coalesced over 250 ms with an early retry and a 45-second steady directory interval. Private Internet members retry the owner's onion address with jitter and back off. A new member does not reset every outstanding signed front-page challenge. Overlapping dials converge on one link. The outgoing public volunteer can check the next daily address and renew when unanswered. Daily rotation was checked with local logic tests, without observing a real 24-hour transition.
- An owner signs the network, revision, expiry, nonce and the ordered block digests. Existing readers can acknowledge the current index to its sender whether or not they downloaded it. For a 2 MiB fixture, the challenge and response fell from 6,114 to 338 bytes on an unchanged refresh. This measures application messages only. It excludes front-page data, transport, availability notices and Tor overhead.
- Collection blocks are 24 KiB. The download window has eight requests in flight at most and selects up to three providers. Small files can use one provider. SHA-256 must match before each block is accepted. Text is compressed with bounded expansion. A sender serves at most 96 blocks per requesting peer per ten seconds. A stalled transfer has limited retries and pauses after a minute. Resuming requires the reader.
- Each Internet's owner remains the source of a fresh signed index. Discovery, private memberships and available publishers are finite. A fully saturated neighborhood can lack a free referral. A local Rust pressure test exercised 10,000 successive introductions at a full node with an undrained recipient queue. Replies stayed within 320 bytes, the queue stayed within 20 and no extra peers were retained. This does not measure concurrent Tor capacity or prove connectivity for a large deployment.

Regular HTTPS and onion requests always use the guest's own Tor path. Shared files do not enter a website's origin, cookies, history or cache. No visitor becomes a web exit. More replicas may distribute upload work. They cannot guarantee faster origin loads. Regular tabs have scripts and images enabled by default, which increases exposure to fingerprinting. Use **Private networks only** at boot to avoid Global participation. There is no anonymity guarantee.

## Live Tor results

Two or three fresh QEMU/KVM guests ran at once with two vCPUs, 2,304 MiB RAM each and separate Tor clients. The control used the 0.6.0 reading preview, SHA-256 `4f37a60da9e18e1ce288e6e9436e5b64288292c930b2ff84d8457f45e64a5c69`. Disposable test images added counters and throwaway membership material. Global discovery used the actual two-slot protocol over live Tor with an isolated test label so strangers could not affect the peer count. The page tests used private Tor Internets with one or two direct neighbors per guest. The test code never recorded visited content, addresses of peers, exit addresses or invitation keys. No test credentials or telemetry are included in the distributable image.

### Peer discovery

Medians are from one cohort per condition. The probe clock starts after the boot service is available. Guest uptime includes boot and initial service startup. The Global trio held both links for an additional eight seconds. The private guests retained their expected count at each page check and at the end of the run.

| Cohort | First link from probe, before → after | All links from probe | First link from boot | All links from boot |
| --- | ---: | ---: | ---: | ---: |
| Global, three guests | 21.69 → 16.49 s | 28.52 → 20.90 s | 36.70 → 31.95 s | 43.93 → 42.01 s |
| Private, two guests | 21.71 → 6.85 s | 21.71 → 6.85 s | 32.75 → 20.94 s | 32.75 → 20.94 s |
| Private, three guests | 12.85 → 9.16 s | 28.90 → 13.01 s | 23.01 → 21.71 s | 41.07 → 28.87 s |

The table uses the final binary for Global. An earlier candidate before the rotation guard also held both links in all three guests. Its medians were 14.75 s to first contact and 17.08 s to both links from the probe, or 35.03 and 38.18 s from boot. Those additional samples are labelled `interim` in the CSV. The variation across runs matters when interpreting small differences.

### Browser measurements

Each guest submitted the same four targets through the built-in browser with images and JavaScript on. Even-numbered guests reversed the order. Each guest also passed a separate Tor Project connection check. All 50 navigations retained an ephemeral, sandboxed WebKit context. A 52-second deadline and expected page markers determined completion. First readable text was the first sample with at least 40 visible characters in the viewport. Only validated, completed loads contribute to timing and median size. A page can display text and still miss the deadline. Guest non-loopback counters measure received plus transmitted bytes, including concurrent peer and Tor activity. Decimal MB are used.

| Site | Completed before → after | Readable median | Full load median | Median MB per successful page | MB across all attempts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tor Project HTTPS | 5/5 → 5/5 | 1.66 → 1.42 s | 8.05 → 6.76 s | 1.400 → 1.386 | 7.005 → 6.929 |
| Tor Project onion | 5/5 → 5/5 | 3.04 → 2.97 s | 8.34 → 8.02 s | 1.349 → 1.361 | 6.775 → 6.808 |
| Debian HTTPS | 2/5 → 2/5 | 1.47 → 2.72 s | 7.31 → 7.21 s | 2.519 → 2.524 | 5.085 → 7.655 |
| Debian onion | 3/5 → 2/5 | 5.60 → 9.00 s | 28.64 → 41.00 s | 2.654 → 2.617 | 8.305 → 8.551 |

Across the 20 page attempts per build, 15 completed before and 14 after. Median readable time went from 2.32 to 2.54 seconds and median completion from 9.17 to 8.00 seconds. Total traffic increased from 27.17 to 29.94 MB, including 0.22 and 5.92 MB respectively spent on incomplete attempts. Connection checks are excluded from page statistics. Several failures appeared around ten seconds without a committed document. Others committed but missed the deadline. The counters cannot identify the failing layer.

| Neighbors per guest | Completed | Readable median | Full load median | All traffic per attempt |
| --- | ---: | ---: | ---: | ---: |
| One | 6/8 → 5/8 | 2.40 → 2.51 s | 9.79 → 7.99 s | 1.342 → 1.254 MB |
| Two | 9/12 → 9/12 | 2.32 → 2.56 s | 8.34 → 8.02 s | 1.370 → 1.659 MB |

The sample is small, the site mix among successes changed, Tor circuits varied and the host had concurrent CPU and memory load. Host status probes timed out during part of the three-guest run. The guests still reported all measurements. These observations do not establish a causal speedup, a general bandwidth reduction or a relationship between peer count and ordinary website speed. Page runs preceded the final unchanged-index optimization, minor launcher changes and the daily volunteer renewal guard. The page tests contained no published collection and did not cross a daily rotation.

### Peer transfers

Five synthetic files including a 128 KiB inert archive fixture were delivered to a second browser in 1.06 s with 207,146 guest network bytes. A separate three-guest test used an owner publishing from WebKit and an opted-in replica. The reader reported two contributors, a visible page in 2.89 s and 211,372 bytes. The tests checked a local image, ignored external and scripted content, local document navigation, search, archive digest, sharing consent and clearing state. One sample per topology cannot isolate the effect of adding a provider. No synthetic archive entered the installer.

A separate two-guest private Tor run used an actual Debian package. The first guest refreshed APT, downloaded the 53,228-byte `hello` package through Tor and published it. The second received 53,228 bytes from its peer and checked the received digest, then independently refreshed the catalog and verified the exact Debian candidate. The disposable test service supplied installer approval, installed it and checked the program's output. This tested the privileged verifier and APT installation. A person did not type a password or walk through the graphical owner prompts.

## Checking the evidence

See [browser samples](atlas-web.csv) and [discovery samples](atlas-discovery.csv). Run `python3 -B tests/atlas_report.py` with the project's Python test dependencies to recompute medians, traffic and index sizes. Run `python3 -B -m unittest discover -s tests` for the offline checks. The live fixtures in `tests/peer_web_vm.py`, `tests/atlas_vm.py`, `tests/packages_vm.py` and `tests/web_launch.py` are for disposable guests only. Never install or distribute test media. Each live Tor run may produce different results.
