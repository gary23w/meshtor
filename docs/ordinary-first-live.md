# Ordinary first visits and verified providers over live Tor

The normal browser loaded all 24 pages per build. With three direct neighbors, the updated guests showed readable HTTPS text 238 ms sooner and onion text 1,733.5 ms sooner at the median. With one neighbor both were slower. Across all three stages the HTTPS first-text difference was only 6.5 ms. These runs do not establish a general speedup from adding peers.

## Ordinary websites

Medians from the [visit records](ordinary-first.csv). Each numbered row has four visits per build. All peer counts were stable at the start and end of every round. The first value in each pair is the original release and the second is the updated build.

| Route | Direct neighbors | Text visible (ms) | WebKit complete (ms) | Bytes to text | Bytes through completion |
|---|---:|---:|---:|---:|---:|
| HTTPS | 1 | 1,383.5 → 1,423.5 | 7,495.5 → 9,576 | 25,012 → 23,028 | 1,379,701 → 1,381,354 |
| HTTPS | 2 | 2,059.5 → 2,084 | 13,020.5 → 7,585.5 | 22,885 → 22,601 | 1,406,789 → 1,381,575 |
| HTTPS | 3 | 1,238.5 → 1,000.5 | 7,111.5 → 5,546.5 | 23,778 → 23,069 | 1,364,915 → 1,371,570 |
| HTTPS | All | 1,383.5 → 1,377 | 9,578.5 → 7,338.5 | 23,247 → 22,720 | 1,389,559 → 1,376,700 |
| Onion | 1 | 2,703 → 3,822.5 | 6,884 → 8,852.5 | 62,978 → 64,216 | 1,345,710 → 1,359,640 |
| Onion | 2 | 4,320 → 3,318 | 9,512 → 7,769.5 | 106,996 → 50,929 | 1,409,673 → 1,346,959 |
| Onion | 3 | 4,890.5 → 3,157 | 10,390.5 → 10,201 | 123,675 → 54,783 | 1,418,873 → 1,348,419 |
| Onion | All | 3,704.5 → 3,483 | 8,994 → 8,875.5 | 78,342 → 57,863 | 1,365,698 → 1,351,615 |

The two readers transferred a total of 33,459,252 bytes before and 32,831,110 bytes after for all page visits, excluding the separate verification requests. One updated HTTPS page took 10,599 ms to show text. The previous maximum was 3,960 ms. One updated onion page became readable after 6,152 ms and completed after 30,007 ms. Medians hide those waits.

The median local route release for HTTPS moved from 49.5 to 46.5 ms. Most time elapsed after release. For onion, the confirmed stream wait moved from 3,323 to 2,985 ms. The normal browser still contacts the site through its own Tor client. No ordinary page was obtained from a peer.

The separate Tor checks returned a positive result 12/12 times before and 11/12 times after. The second check on updated guest 1 at one neighbor failed after 10,123 ms without a navigation commit. WebKit reported event 0 and error 19. That request gave no egress result. Subsequent checks on that guest succeeded. There was no rerun to replace the miss.

## Connections and privacy

[Global transport](../src/live.rs) starts with port 443 as the predicted exit port and allows for up to eight neighbors before disabling spare circuit preparation at 20 open tunnels. This threshold is not a request to open 20 circuits. The client keeps its existing minimum. No website address, browsing history or page hint is supplied to discovery. The secondary introduction lookup pauses at two authenticated neighbors and the primary at four. An unnecessary outgoing attempt can stop before the handshake if the matching link arrives or the target is reached. Private-only and offline boot do not enable this policy.

In the [discovery records](ordinary-discovery.csv), times and bytes start when each guest launched its controller. Both initial guests reported a link within 12.492 seconds before and 20.324 seconds after. Guest 3 reported two neighbors at 13.834 and 72.795 seconds respectively. Guest 4 reported three at 27.172 and 28.248 seconds. These intervals exclude earlier startup work and come from one run per build. The change did not demonstrate faster discovery. These delays are excluded from the page medians. A user can browse once the Tor gateway is ready even with zero neighbors.

Across the four separate controller start-to-target windows, the guests counted 4,402,006 bytes before and 6,822,371 after. These unequal windows include different amounts of Tor bootstrap and retry traffic. They do not measure incremental discovery cost. The extra 2,420,365 bytes in those windows exceeded the 628,142-byte reduction during page visits. The experiment does not show a lower total cost for a new session.

## Explicit public asset transfers

The [transfer records](provider-selection.csv) are separate from page navigation. Guest 3 offered the same 400,775 bytes of synthetic PNGs to a four-guest group. The stock browser used individual file selection. The updated browser imported the [publisher tool's](../tools/site_images.py) single `site.mtpack`, selected consent in the QA form, and verified the displayed token. The fixture used the reserved example.org origin in an isolated group. No site owner was contacted, no live site authorization was claimed and no production listing was created.

Guest 1 requested a fresh copy three times per stage, clearing it after each transfer. Guests 2 and 4 became providers only after obtaining their own verified copies and explicitly sharing. `offering` counts the holders configured to share. `contributors` counts those actually credited with verified blocks. Timing runs from selecting the offer until the browser shows its open-with-assets action. It excludes prior discovery and any subsequent visit. The receiving guest's bytes include transport overhead. Extra providers still have to obtain their own initial copies and pay their own upload costs.

| Configured providers | Build | Successful reads | Contributors per read | Median to verified copy (ms) | Median reader bytes |
|---:|---|---:|---|---:|---:|
| 1 | before | 3/3 | 1, 1, 1 | 2838 | 490916 |
| 1 | after | 3/3 | 1, 1, 1 | 3198 | 492420 |
| 2 | before | 3/3 | 2, 2, 2 | 2338 | 489344 |
| 2 | after | 3/3 | 2, 2, 2 | 2826 | 496082 |
| 3 | before | 3/3 | 3, 3, 3 | 2707 | 497578 |
| 3 | after | 3/3 | 3, 3, 3 | 2343 | 493082 |

On the updated build, all nine reader transfers used the expected number of contributors. The median fell from 3,198 to 2,343 ms as the number of providers grew from one to three, a 26.7% reduction. Median traffic was about 493 kB at both ends. These transfers still cost more bytes than the 400,775-byte file payload alone. The stock reader was faster at one and two providers. At three providers, the updated reader was 364 ms faster than stock (13.4%). This experiment cannot isolate the scheduler from variation in Tor links or show an end-to-end gain on a nonparticipating website.

There was one additional failed relay setup on the updated build. Guest 4 found the offer and clicked Get assets, then waited 100 seconds without seeing a verified copy. The probe could not distinguish a stalled transfer from a stalled display. The original failure is present as a separate relay row with unavailable timing and traffic counters. The test cleared that selection. Guest 2 obtained a verified copy in 6,982 ms and shared it. With the two providers available, the retry on guest 4 completed in 5,560 ms with two contributors. The failed acquisition is excluded from the reader medians. A diagnostic added to the test probe after that run now reports elapsed time, bytes and progress on timeout.

The stock pack comparison took place after the two ordinary website groups, on fresh Tor routes. A preliminary control group lacked the asset probe and produced no pack observations. The corrected control used the same stock image and individual file selection. A browser with no providers can still browse normally. A provider can associate a request with a pack, time and mesh session. [Publishers and readers](site-images.md) must opt in. No ordinary page visit triggers a peer request.

To exercise these paths in a disposable QA guest, use the [controller](../tests/speed_vm.py) with `--disposable --staged`. Command 1 runs the two browser visits and egress check. Use `--source-images` on the control or `--built-pack` with the generated file on the updated image. Commands 4, 5, 6 and 7 publish, fetch, clear and explicitly relay the fixture. Command 9 stops the controller. The controller requires the test boot marker, isolated service configuration and local test serial devices. It refuses an installed system.

## What the browser measured

The [first-visit probe](../tests/web_launch.py) activated the address bar in a fresh MeshTor Web process with JavaScript, pictures, an ephemeral context and the WebKit sandbox enabled. Each visit used the regular browser route. There was no asset offer, subscription, cached page or peer proxy in these tests. A new browser process does not imply a fresh Tor daemon, exit or guard.

- For each build the first two guests started together. A third and then a fourth guest joined. The two original readers each ran two rounds at every stage. They opened the Tor Project HTTPS home page and the Tor Project onion home page in opposite order, reversing the order in round two. Both readers then requested the Tor Project egress check. Only an affirmative `IsTor` response counted as a verified check. No address from the response was recorded.
- Timing starts on address submission, after the application has started. `release_ms` measures the local browser route becoming available. An optimistic HTTPS route can still be waiting for an exit or TLS. An onion route waits for the confirmed stream. `commit_ms` is the WebKit navigation commit.
- `readable_ms` is the first probe to find at least 40 characters of laid-out text in the visible viewport. It approximates text availability and does not measure physical display paint. `load_ms` ends when WebKit reports completion. Page success required the expected destination type and a Tor Project marker in the main document. The separate egress check has no text probe.
- All byte counts are sums of the reading guest's non-loopback receive and transmit counters. They include Tor, mesh housekeeping and other traffic inside that measurement window. They exclude boot, discovery before the visit, the serving peers' separate traffic and any later background requests. A median byte count is computed from individual totals. It is neither an HTTP body size nor a network-wide cost.
- The [records](ordinary-first.csv) use `torweb`, `onion` and `tor` for HTTPS, onion and the egress check. `peers` and `end_peers` bracket the round. `exit` covers the entire three-request round. A failed check can therefore have the same round status as two successful page visits. `-1` denotes unavailable time or no recorded error in the corresponding fields. Run `python3 -IB tests/ordinary_report.py` to recalculate the tables.

## Reproduction and scope

The base was MeshTor OS 0.6.3 amd64, ISO SHA-256 `6c4e34c06aa41e22027a810bda60acdbfe8e00fcc3166c0dbd8f48ec793d17eb`. Diskless KVM guests used 1,280 MiB and two virtual CPUs each. A temporary initramfs added the [disposable controller](../tests/speed_vm.py) and probes. For the updated group it also replaced the live transport, `bulletins.py`, `subscriptions.py` and `browser/bulletins.js`. The tested live binary SHA-256 was `ea32c97e2b4c2d6530b8841c791996549da3a7aa5a45c45a3a50790db353a189`. No ISO was republished.

The Global code ran over live Tor with a fresh random discovery label per group. This kept other users out of the measurements. The QA serial channel returned numeric events. The probes recorded no browsing payloads, credentials, onion identities, exit addresses or packet traces. The base and updated measurements ran sequentially. Routes, circuit age, service load and host contention differed. A local build overlapped part of the baseline and a separate guest ran during part of the updated test. This is a small test of one website through two routes on a single host. It cannot establish production-scale throughput or separate the effect of time from the effect of adding a neighbor.
