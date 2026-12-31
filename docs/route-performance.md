# Global discovery and first visits on live Tor

## What changed

- A new authenticated Global connection now saves up to three eligible introductions that normally wait for the other peer to call. At 3.8 seconds it can try them once if still needed. It reuses the bounded dial queue and identity checks. An isolated node can give a queued contact five seconds to connect before volunteering, and can switch its role once after a failed alternate lookup and a 10–19 second randomized delay. The old delay was 14–29 seconds.
- A first request can give up on a stalled HTTPS stream setup at six seconds or an onion setup at ten seconds, down from eight and twelve. The first connection gets one sequential recovery within the same 45-second total budget. The initial download buffer is 32 KiB. The gateway can forward a shorter reply immediately. It never sends a duplicate page request for this optimization.
- Publishers can prepare [independent packs for HTTPS and onion mirrors](site-images.md) from one snapshot. MeshTor Web accepts either ordering of the same two required public cache directives. The user still chooses the pack and each origin still approves its own copy. Those changes apply only at participating sites and were tested locally. The browsing benchmark measures ordinary visits.

## What the measurements show

The two late joiners reached their targets sooner. The initial pair took longer. **Onion reliability improved, HTTPS reliability fell and neither route used fewer bytes on comparable completed visits.** These runs do not establish a general speedup as neighbors join.

Two groups of four diskless guests made **96 ordinary page visits and 24 separate Tor checks**. Both groups reached one, two and three direct neighbors. A host interruption delayed the updated three-neighbor page measurements by approximately nine minutes after discovery. All eight HTTPS and all eight onion attempts in that stage finished on the updated build. The favorable timings in that stage need a repeat without the gap.

- **Discovery.** The third guest reached two neighbors in 29.83 seconds, down from 57.32. The fourth reached three in 20.33 seconds, down from 23.21. Time from the first link to the last actually increased for both late joiners, from 4.43 to 7.24 seconds and from 4.46 to 8.25 seconds. The time saved was in getting the first link. This run does not establish that reverse dialing accelerated the additional links.
- **Readable pages.** With three neighbors, median time to text fell from 2.39 to 1.51 seconds on HTTPS and from 9.99 to 5.06 seconds on onion sites. With one neighbor, the same metrics rose from 1.38 to 1.90 seconds and 3.96 to 8.37 seconds. More onion pages became readable overall but fewer were readable in five seconds.
- **Traffic.** With the same successful visit pairs, HTTPS used 0.9% more bytes and onion sites used 0.5% more. Three early failures explain the apparent saving across all HTTPS attempts.
- **Scope.** No third-party site was enrolled for asset sharing. Peer discovery and a site's own connection are separate. Extra neighbors can offer public packs on participating sites. These measurements used ordinary browsing through each reader's own Tor client.

### First visits

Each cell runs from baseline to updated. Times and per-visit traffic are medians. KiB includes both directions. A row groups both publishers unless a site is named.

| Route | Target neighbors | Readable | Complete | To text (s) | Complete (s) | KiB to text | KiB per attempt |
|---|---|---|---|---|---|---|---|
| HTTPS | 1 | 8/8 → 8/8 | 8/8 → 8/8 | 1.38 → 1.90 | 6.00 → 9.48 | 20.9 → 26.0 | 1894.8 → 1958.1 |
| HTTPS | 2 | 8/8 → 5/8 | 8/8 → 5/8 | 1.34 → 2.06 | 6.79 → 9.06 | 22.1 → 20.6 | 1908.7 → 1350.7 |
| HTTPS | 3 | 8/8 → 8/8 | 8/8 → 8/8 | 2.39 → 1.51 | 6.39 → 7.53 | 26.6 → 24.0 | 1948.9 → 1917.7 |
| HTTPS | All | 24/24 → 21/24 | 24/24 → 21/24 | 1.39 → 2.01 | 6.31 → 8.69 | 22.2 → 23.1 | 1948.9 → 1421.9 |
| Onion | 1 | 8/8 → 8/8 | 7/8 → 6/8 | 3.96 → 8.37 | 10.72 → 14.84 | 58.3 → 84.5 | 1930.4 → 1740.3 |
| Onion | 2 | 6/8 → 8/8 | 4/8 → 7/8 | 5.90 → 4.94 | 9.29 → 12.51 | 47.0 → 51.4 | 1309.1 → 1946.8 |
| Onion | 3 | 7/8 → 8/8 | 6/8 → 8/8 | 9.99 → 5.06 | 31.62 → 15.32 | 83.0 → 46.6 | 1937.7 → 1944.7 |
| Onion | All | 21/24 → 24/24 | 17/24 → 21/24 | 5.14 → 5.77 | 10.72 → 12.51 | 58.8 → 56.3 | 1360.6 → 1740.3 |

| Site | Readable | Complete | To text (s) | Complete (s) | KiB per attempt |
|---|---|---|---|---|---|
| Tor Project HTTPS | 12/12 → 10/12 | 12/12 → 10/12 | 1.34 → 1.44 | 7.37 → 8.34 | 1342.4 → 1343.1 |
| Debian HTTPS | 12/12 → 11/12 | 12/12 → 11/12 | 1.58 → 2.06 | 6.04 → 9.06 | 2469.1 → 2474.6 |
| Tor Project onion | 10/12 → 12/12 | 10/12 → 12/12 | 3.37 → 4.01 | 9.04 → 10.22 | 1329.8 → 1340.5 |
| Debian onion | 11/12 → 12/12 | 7/12 → 9/12 | 8.63 → 9.05 | 43.45 → 37.21 | 2515.4 → 2572.0 |

### Discovery

Times start when the guest controller begins observing the local service. The two initial readers observe the same first link from opposite ends. The other two guests each join an existing group.

| Guest | Target | Gateway (s) | First neighbor (s) | Target reached (s) | KiB through final observed change |
|---|---|---|---|---|---|
| 1 | 1 | 3.43 → 13.28 | 18.83 → 34.00 | 18.83 → 34.00 | 3663.1 → 3197.6 |
| 2 | 1 | 0.21 → 13.29 | 18.19 → 35.02 | 18.19 → 35.02 | 1039.9 → 3252.6 |
| 3 | 2 | 2.22 → 5.24 | 52.89 → 22.59 | 57.32 → 29.83 | 2309.7 → 2333.9 |
| 4 | 3 | 8.59 → 0.21 | 18.74 → 12.09 | 23.21 → 20.33 | 2870.4 → 1032.0 |

### Traffic and deadlines

Both deadlines use all attempted pages as the denominator. Matched traffic includes only visits that completed in both builds in the same reader, round, stage and site position. Matching controls for different completion counts, while the circuits and traffic on the network still vary. Totals exclude the separate Tor egress checks.

| Route | Text by 5 s | Text by 10 s | MiB across all attempts | Matched pairs | MiB on matched pairs |
|---|---|---|---|---|---|
| HTTPS | 23/24 → 20/24 | 24/24 → 21/24 | 44.83 → 40.25 | 21 | 39.82 → 40.17 |
| Onion | 10/24 → 8/24 | 16/24 → 17/24 | 38.88 → 45.83 | 15 | 25.80 → 25.92 |

### Failures and checks

- All twelve baseline Tor checks and eleven of twelve updated checks confirmed Tor egress. The remaining check failed before a response, so that round lacks an independent egress confirmation. Neither the test nor the gateway enabled a direct fallback. Removing the same reader, stage and round in both builds leaves 22 attempts per route and build. HTTPS completions were 22 → 19 with median text 1.42 → 1.67 seconds. Onion completions were 15 → 19 with median text 5.14 → 5.54 seconds.
- The three failed updated HTTPS pages were all in the first round with two neighbors. The affected URLs were the Tor Project homepage on each reader and Debian on reader 1. The failures occurred after 10,113, 10,388 and 10,112 ms respectively. The missing Tor check on reader 2 occurred earlier, at the end of the one-neighbor stage, after 10,118 ms. All four had event 0 and code 19, with no recorded HTTP response or page commit. The same readers subsequently loaded each one successfully without any configuration change. The original failures remain in the tables.
- The gateway released those navigations within 38–43 ms. This marks when the browser can start. The remote connection may still be in progress. The probe cannot determine whether either connection attempt timed out inside Arti. The six-second limit covers the first setup attempt, and the ten-second delivery guard starts after dialing. The observed failure times alone cannot show that reverting to an eight-second limit would help.
- The baseline had three onion failures without a response. Four additional baseline Debian onion visits and three updated ones had visible text but missed the full-load deadline. Each such visit had between two and fifteen pending resources. In the updated group the counts were two, six and four. The test recorded no resource names.

### How much does the pause matter?

Run `python3 -IB tests/route_report.py --first-two` to exclude the final stage from **both** builds. This leaves 64 page attempts and 16 checks. HTTPS completed 16/16 → 13/16 with median text 1.38 → 2.06 seconds. Onion sites reached text 14/16 → 16/16 and completed 11/16 → 13/16, with median text 4.57 → 6.22 seconds. Matched traffic rose 1.4% on HTTPS and 3.2% on onion sites. The conclusions on overall speed, reliability and bandwidth are the same.

## How to interpret these numbers

- The baseline already contained the Global and first-visit work from [the previous comparison](ordinary-first-live.md). Its live binary had SHA-256 `ea32c97e2b4c2d6530b8841c791996549da3a7aa5a45c45a3a50790db353a189`. The updated binary was `6b1bfe3a05eb9c44554cceb4f308eac13f2f19cb3dc5f21074ccba01c0b0b932`.
- Both groups booted the same 0.6.3 diskless ISO, SHA-256 `6c4e34c06aa41e22027a810bda60acdbfe8e00fcc3166c0dbd8f48ec793d17eb`, with temporary boot overlays. Each guest used two virtual CPUs. The readers used 1152 MiB each. Additional peers used 576 MiB each and ran the same mesh and portal services with the desktop launcher idle. The updated group also included the revised cache directive check. No QA controller was installed in a distributed image.
- Each group used its own random test discovery label and otherwise exercised the Global discovery and transport code over live Tor. No third-party mesh participants, account credentials or private browsing sessions were used. Only controlled numeric results were retained. The external websites were the normal Tor Project and Debian home pages and their built-in onion counterparts. These visits used no preselected packs or website-side changes.
- The first two visitors ran two rounds at each stage. Guest 3 and then guest 4 joined as additional neighbors. Within a round each reader started a new MeshTor Web process with an ephemeral sandbox and normal images and scripts for every destination. Order reversed between readers, then swapped on the next round. Each pair of readers ran in parallel. Every round ended with a separate Tor egress check. Processes were fresh while the guest Tor daemon stayed running.
- The [visit records](route-visits.csv) retain site labels, observed neighbor counts at both ends of the round, release, WebKit commit, text, completion, interface counters, errors and checks. `torweb` and `debian` are HTTPS. `onion` and `debonion` use the onion library. `tor` is a separate verification request, successful only if the Tor Project check returned `IsTor` true. A round's `exit` field includes all five requests. The report determines success independently for each visit. Counts are observations at the beginning and end of a round and cannot detect momentary changes mid-round.
- The clock starts on address submission. The [browser probe](../tests/web_launch.py) checks the expected destination and body marker, sandbox and browser settings. A page needs a matching host and scheme (a secure upgrade is allowed), a committed 2xx response, the sandbox and no recorded fault. Readable means at least 40 laid-out characters detected in the viewport, a proxy for useful content. A complete page must pass its body marker. An unfinished response with visible text also has to match the expected title to qualify as readable. Partial responses never count as complete. A time of -1 means the event was unavailable. The per-page wait limit was 52 seconds. For completed pages WebKit can signal completion before the text probe returns, in which case the counters include the later observation. Overall interface bytes include unsuccessful attempts.
- Bytes are received plus transmitted on the reading guest's non-loopback interfaces, including Tor framing, mesh maintenance and background activity. The counters start just before submission. They cover only the measurement windows. They exclude other guests' traffic and earlier boot work. The [discovery counters](route-discovery.csv) start in the guest controller, sometimes after Tor is already ready. They cover different amounts of bootstrap work. Do not treat them as exact Tor discovery costs.
- This is a small, sequential comparison on a shared host. A separate 2 GiB interactive VM started during the second round of the updated pair. Its CPU, memory and network usage could affect subsequent timings. It was outside the test network and its activity was neither controlled nor inspected. The host had about 2 GiB free and WSL commands stalled when adding guest 4. After that guest reached three neighbors, WSL stopped accepting commands for about nine minutes. No requests were sent to the two readers by the controller during this gap. The third stage ran with a longer-lived Tor client and must be interpreted separately. Circuit age, exit performance, site load and time since boot vary. Peer count increases with time, so a faster result at a larger count does not establish causation. The preliminary two-reader run was stopped before adding peers to free the host for a separate graphics measurement. It observed first contact at 45.6 and 45.3 seconds, 8/8 completed HTTPS visits and 4/8 completed onion visits. Its scoring lacked the later status and title checks, so it is excluded. Both comparison groups were started from scratch with new test labels and the same expanded response checks. Each website still goes through the reader's own Tor client. Ordinary requests and search terms never go to neighbors for this optimization.

Recompute the tables with `python3 -IB tests/route_report.py`. The [guest controller](../tests/speed_vm.py) uses `--disposable --staged --two-sites` with isolated QA configuration, the disposable boot marker and local serial controls. Command 1 starts one round. Command 9 exits. The probe refuses an installed system.

## Reproducibility

These are SHA-256 digests of the isolated performance build and its test inputs. The performance binary was built before the separate Chat changes were merged. An integrated release ISO can have different code and timings.

| Input | SHA-256 |
|---|---|
| Updated `src/live.rs` | `fed37ce4575b9a8ef476da6ed590e4a5363ff16d781e2394d9180714a20a21e8` |
| Updated `src/gateway.rs` | `082ab8d0082c70337d739a40e566ee56caf7bf4b682066075a356df3b55b124d` |
| `src/social.rs` at build time | `84c1e97693752acc9caa9f98855a8efcaab245148c16306d5427152d9682a450` |
| Updated `webassets.py` | `4ea154179a02a9954ad4fb5d4c782a711e18b699132e2211abd9e5bc34f9374b` |
| Publisher tool `tools/site_images.py` | `3e9283c4dff0bac906dca18aca3932165c05be453dbe6d4aaf0e8d413c84aae0` |
| `tests/web_launch.py` | `a6b4691e0add090195f3f1c810e121c77c1a2274a1a12fac848b74ac9a5bb275` |
| `tests/speed_vm.py` | `03b103abdb470f6295960431d37722997a7c82492cca2db26d25dd82999bb372` |
