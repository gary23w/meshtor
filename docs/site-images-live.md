# Website asset and discovery trials

## Setup

Each test group used three new diskless KVM guests on the same machine, two virtual CPUs each, real Tor and a disposable discovery namespace. The host booted them within a few seconds of each other. The tests used the normal browser UI, browser sandbox and ephemeral site sessions. No test listing appeared on production Global. No account, credentials, browser history, packet capture, user address or onion identity was retained.

The baseline used the existing local Global transport and desktop. These were temporary RAM overlays on MeshTor OS 0.6.2 amd64, not fresh ISO releases. The only differences in the tested production code were discovery and the website image feature. One preliminary boot group ran the old coordinator, so it was shut down and excluded before measurements. The [guest coordinator](../tests/assets_vm.py) and [web probes](../tests/assets_visit.py) are test-only. The [publisher](../tests/assets_site.py) ran behind a separate temporary v3 Tor service with no public TCP listener.

- Base ISO SHA-256 `05e94fa28093bbf921e6fc3c2242358045320321b53b00150549c8e37bf72018`
- Global executable before `e1d7363bb099d5dc92f7df88294c4afe351d13886c63b5619f212dab2450849f`, after `749fd149b74f7e9cfc4cf9511e68cdc0c379f36a334603afaebf47def99d732e`
- Browser module before `7b42d8ca45a82f6c5cd32e0d751596d5ccfbb3289c86b33917dcf0db3de2e7e9`, after `8937dc4d5e925363b15c74d27fb2964382e650d31cfee99f00eb2c6cb1f41c4f`

## Ordinary websites

The first group of each build had 1,792 MiB per guest. Two readers visited the same Tor Project homepage over both HTTPS and its onion address. They used opposite orders and reversed them on the second of three rounds. The separate Tor check endpoint returned a positive result in all 12 checks. All 24 ordinary page visits completed and passed the sandbox and browser checks.

The [browser data](site-browsing.csv) include a row for each visit and check. Readable means the probe found at least 40 characters laid out in the viewport. End means WebKit finished loading. Network columns count non-loopback guest interface bytes between the action and the end of the load. They include Tor, discovery, unrelated guest traffic and protocol overhead. The combined median is calculated from per-visit sums, before rounding. Times and byte counts are medians unless marked otherwise. The first text measurement is a sample, so it can lag the load callback by a few milliseconds.

| Site | Build | Visits | Readable s | End s | Slowest s | RX bytes | TX bytes | Combined bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| HTTPS | before | 6 | 1.091 | 6.713 | 7.839 | 1261450 | 113553 | 1374192 |
| HTTPS | after | 6 | 1.002 | 5.104 | 6.730 | 1265375 | 115819 | 1380135 |
| Onion | before | 6 | 3.652 | 10.644 | 14.419 | 1261603 | 97648 | 1359822 |
| Onion | after | 6 | 3.3765 | 9.5655 | 14.089 | 1269779 | 115818 | 1388359 |

Across the 12 website visits per version, combined receiver traffic went from 16,485,944 to 16,764,558 bytes. These pages had no opt-in. They did not request anything from peers. Their timings reflect different real circuits, host conditions and service response times. The observed improvements cannot be attributed to peer delivery. The ordinary HTTPS test had no participating publisher. Positive pack authorization was exercised live on the controlled onion site and locally against HTTPS origin checks.

## A participating onion site

A second group of three guests per build used 1,408 MiB each. The origin served the same HTML and two static PNGs totaling 400,775 bytes. On each reader we opened three fresh browser sessions. Baseline visits used the address bar. After the update guest 3 published the files and each reader clicked **Get images** once. For timed visits the reader clicked the new button to open the live site using the verified pack. This button includes the cost of handing the bytes to WebKit and performing a fresh authorization check.

| Site | Build | Visits | Readable s | End s | Slowest s | RX bytes | TX bytes | Combined bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Participating onion | before | 6 | 3.6045 | 6.540 | 44.195 | 479860 | 40789 | 521189 |
| Participating onion | after | 6 | 3.2445 | 3.2495 | 3.869 | 31035 | 14783 | 45818 |

All 12 measured fixture visits verified the live HTML, the CSS image sources and the two expected colored regions on screen. The [fixture observations](site-images.csv) use 2 for two origin URLs and 20 for two local data URLs. The paint check happens after timing and stores no screenshot. The first two public-group warm-ups received valid HTML but a preliminary JavaScript image test failed. They appear with zero image and paint results and are excluded from the comparison. We switched to computed styles and checking the two displayed colors inside the disposable guest.

### What the copy costs

The [two setup downloads](site-setup.csv) for the image group took 2.799 and 3.463 seconds and used 492,976 and 498,552 bytes. Per visit, median completion fell 50.3% and median combined traffic fell 91.2% after setup. The margin is smaller when you count setup.

| Work at the reader | Time | Combined traffic |
| --- | ---: | ---: |
| First setup plus first visit, guest 1 | 5.429 s | 539,882 bytes |
| First setup plus first visit, guest 2 | 6.844 s | 547,016 bytes |
| Six origin visits | | 3,413,776 bytes |
| Six approved visits excluding setup | | 272,286 bytes |
| Six approved visits including both copies | | 1,263,814 bytes |

These first-use times add two separate measured actions. They exclude waiting for discovery, finding the listing, reopening the browser and user interaction between clicks. The two first-use totals were higher in bytes than the median origin visit. Over six visits, including both copies reduced receiver traffic by 63.0%. These figures count the receiving VMs, including their upstream traffic. They do not count the publisher's upload a second time or account for every relay in the network.

This first implementation is limited to [explicit public image packs](site-images.md) and cooperating root pages. It does not accelerate dynamic HTML, scripts, login pages, queries or arbitrary sites. It works best when the images are reused.

### Withdrawal and fallback

- In the public test group guest 3 published the pack. Guest 1 fetched it, opened the live page and chose to share the copy. After guest 3 cleared its copy, guest 2 fetched the pack from guest 1. Both opened the live page with local images and passed the display check. These auxiliary runs are separate from the timed image group.
- In the image test group the site stopped including the approval header while the readers still held the signed copies. Both readers then used their own Tor routes to fetch the images from the website in fresh browser sessions. Both rendered successfully. They transferred 523,634 and 537,514 bytes and finished in 9.214 and 15.639 seconds respectively.

## Discovery

The [12 discovery observations](site-discovery.csv) time each guest from the start of its desktop probe. These are not power-on times. The probe checked neighbor and gateway state about every 200 ms. It recorded each increase in direct peers. When the first observation already included two peers, that time is used for both milestones.

| Median across six fresh guests per build | Before | After |
| --- | ---: | ---: |
| First direct neighbor | 19.698 s | 14.825 s |
| First neighbor measured from observed gateway readiness | 16.2745 s | 12.939 s |
| Both neighbors | 24.005 s | 20.9215 s |
| RX + TX to both neighbors | 1,345,931 bytes | 1,175,869.5 bytes |

The updated [Global discovery code](../src/live.rs) starts the two lookup tasks sooner and overlaps service publication earlier when still alone. It caps just the first volunteering-slot lookup at ten seconds, leaving the other its full eighteen seconds. It shortens early retry waits and lets an isolated volunteer change slots sooner. Existing dial limits, per-address cooldown, one volunteer per node, authenticated peer links, long-term backoff and suspension once the neighborhood fills are unchanged. There is no new directory, direct IP discovery, extra public slot or saved contact list.

The first-neighbor median dropped 24.7%. The second-neighbor median dropped 12.8%. Whole-guest discovery traffic includes any Tor bootstrapping after the desktop probe started. Some clients already had a route at probe start. Other clients were still starting. The bytes cannot be treated as a direct measurement of the discovery protocol alone.

These samples cover two independent three-guest groups per version, on one host, before then after. Members within a group share events. Six guests are not six independent networks. The tests do not establish a population-wide latency guarantee. The fastest and slowest origin fixture requests differed by almost 40 seconds.

## Reproduction

Run `python3 -B tests/site_report.py` to read the anonymized samples locally. The four CSV files carry observations, in milliseconds and bytes. A negative timing means the event was inapplicable or not seen. The timing tables exclude warm-ups, handoff checks, refusal checks and initial pack transfers. Setup costs are shown separately.

To reproduce the live test, use the [isolated Global lab configuration](global-scaling.md#reproduction) with fresh namespaces, the first three guest names and a private serial device for fixed test commands. Place the three assets test scripts and `global_vm.py`, `web_vm.py`, `web_launch.py` together on the disposable, unprivileged QA import path. Use `assets_vm.py --disposable` as coordinator. Start a test v3 onion service with port 80 mapped to the private Unix socket `web.sock`. Run the fixture script from that service's working directory with `hs/hostname` available and copy only the temporary public hostname to a file named `hostname` beside the probes. Keep this out of release images.

When all three guests report ready, command 2 opens the fixture from the address bar. In the public groups use that once for warm-up, then commands 1, 8, 1 on both readers to run the public website rounds. In the baseline image group, repeat command 2 three times. In the updated image group, command 4 publishes the two fixture files on guest 3, command 5 obtains a complete copy on each reader and command 3 opens the site with it. Run three rounds. For the refusal check, set the empty `decline` flag in the fixture's working directory and use command 0 on both readers. Command 7 shares a verified copy, command 6 clears a copy and command 9 ends the probe. Shut down the guests, stop both temporary origin processes and discard the private test volume.
