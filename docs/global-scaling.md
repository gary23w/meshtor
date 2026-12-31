# Live Tor and Global scaling

## Ordinary HTTPS and onion pages

Two readers visited the public Tor Project homepage and its onion service in opposite orders. The first guest also ran alone. We measured seven visits per site per version. These visits used the browser's own Tor gateway. No peer served any part of those pages.

| Build | HTTPS readable | HTTPS end | Onion readable | Onion end | Total MB |
| --- | ---: | ---: | ---: | ---: | ---: |
| before | 0.943 s | 5.415 s | 4.659 s | 7.986 s | 20.50 |
| after | 1.143 s | 5.604 s | 3.889 s | 8.919 s | 20.72 |

Times are medians for validated visits. Total traffic includes all 14 attempts per version, in decimal MB. Page readiness is estimated from 40 text characters laid out in the viewport. The end column measures the browser load wait with a 52-second test limit. RX and TX are median decimal kB per visit. Counters include discovery, Tor and other guest network activity. They exclude loopback traffic. No packet captures or browsing histories were collected.

[All 63 browser observations](global-browsing.csv) include the intermediate transport trial and separate egress checks. A negative time means the event was never observed or was inapplicable. Release includes waiting for the confirmed onion stream. Public HTTPS can release before remote setup. The probe checked the sandbox, ephemeral context and expected script and image settings. The Tor endpoint is a separate request. A successful check does not prove every individual connection used the same route.

| Site | Peers | Build | Passed | Readable s | End s | RX kB | TX kB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| HTTPS | 0 | before | 1/1 | 0.77 | 4.31 | 1284.5 | 131.8 |
| HTTPS | 0 | after | 1/1 | 1.31 | 5.80 | 1316.3 | 152.7 |
| HTTPS | 1 | before | 2/2 | 3.44 | 11.07 | 1280.6 | 123.9 |
| HTTPS | 1 | after | 2/2 | 0.93 | 5.49 | 1290.0 | 131.6 |
| HTTPS | 2 | before | 2/2 | 1.06 | 6.18 | 1270.3 | 123.6 |
| HTTPS | 2 | after | 2/2 | 1.27 | 6.23 | 1294.3 | 150.4 |
| HTTPS | 3 | before | 2/2 | 0.89 | 5.24 | 1272.9 | 114.1 |
| HTTPS | 3 | after | 2/2 | 1.41 | 5.32 | 1279.4 | 121.3 |
| Onion | 0 | before | 1/1 | 6.06 | 12.03 | 1514.4 | 804.9 |
| Onion | 0 | after | 1/1 | 3.73 | 8.92 | 1450.4 | 750.6 |
| Onion | 1 | before | 2/2 | 3.35 | 6.66 | 1284.4 | 106.6 |
| Onion | 1 | after | 2/2 | 3.89 | 8.05 | 1328.8 | 116.4 |
| Onion | 2 | before | 2/2 | 3.44 | 6.95 | 1296.8 | 103.2 |
| Onion | 2 | after | 2/2 | 6.43 | 11.43 | 1274.1 | 115.8 |
| Onion | 3 | before | 2/2 | 22.86 | 26.17 | 1290.3 | 115.1 |
| Onion | 3 | after | 2/2 | 3.78 | 10.30 | 1304.8 | 118.2 |

Median combined guest traffic per visit went from 1,400,823 to 1,416,738 bytes for HTTPS and from 1,425,512 to 1,427,004 bytes for the onion service. Each combined value is the median of the sums of RX and TX for individual visits.

All 42 page visits across the three versions completed and met the browser checks. Observed neighbor counts matched the target both at page sampling and at stage end. Six of seven baseline Tor egress checks verified. The first reader's one-neighbor check failed before document commit with WebKit code 3. There was no positive egress check for that pair of visits. All fourteen egress checks on the later builds verified.

Ordinary page loads did not consistently improve with more peers. The three-neighbor baseline included an onion visit that took 41.966 seconds to become readable. One slow circuit strongly affects a two-sample comparison. The fourth guest in the final group reported its first neighbor 72 seconds after the probe started and three at 77 seconds. Discovery time is separate from the page and transfer timers.

## Explicitly shared Global pages

The same four online guests stayed connected while the number of providers changed. Guest 2 published a 459,136-byte synthetic page using MeshTor Web. It contained 262,144 bytes of text, with a literal script tag to check text-only rendering, and a 196,992-byte static test PNG. Before each download, the reader had the signed listing and no page blocks. Guest 1 clicked **Get page** in WebKit. It checked the first visible text, the absence of executable elements in the text area, the full text length and the decoded image width. It then compared both received objects byte for byte to the fixture, confirmed sharing was off, and cleared the copy. Guests 3 and 4 separately downloaded, verified and explicitly offered the same signed page between stages.

[Transfer samples](global-transfers.csv) include replica setup and the original publisher withdrawal test. Times below are seconds from the button click, excluding discovery and listing delivery. The first column of measurements counts distinct actual contributors in each of three trials. Traffic is in bytes at the receiving VM up to the complete render. Combined medians are calculated per transfer, so they need not equal the sum of the two direction medians. Counts include Tor overhead and background activity.

The **text** rows use the first working implementation, with base64 for pieces on the peer link. The **binary** rows use the final transport. It keeps text framing on the local socket and sends a fixed-size header with the piece bytes on negotiated peer links. Both versions use the same independently compressed blocks and digest checks. Stock 0.6.2 had no Global page delivery to time.

| Providers | Format | Contributors | Readable | Complete | RX | TX | Combined |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | text | 1 / 1 / 1 | 0.833 | 3.512 | 600816 | 46232 | 645948 |
| 1 | binary | 1 / 1 / 1 | 0.715 | 2.389 | 457408 | 39166 | 496574 |
| 2 | text | 2 / 2 / 2 | 0.915 | 3.536 | 604054 | 48340 | 652394 |
| 2 | binary | 2 / 2 / 2 | 0.713 | 2.708 | 459288 | 41112 | 500400 |
| 3 | text | 3 / 3 / 3 | 0.888 | 3.662 | 601532 | 47830 | 649236 |
| 3 | binary | 3 / 3 / 3 | 0.717 | 2.796 | 459704 | 40526 | 500560 |

### Transfer costs and availability

Across the nine reader downloads of each format, the median combined traffic dropped from 648,582 to 500,400 bytes (22.8%). Median time to readable text fell from 0.888 to 0.715 seconds and median completion from 3.536 to 2.708 seconds. A separate encoding calculation on the same 29 pieces gives 532,663 bytes with text framing and 398,274 bytes with binary framing (25.2% less). This calculation counts only those piece messages. It excludes requests, outer framing, encryption, retries and Tor traffic. Live times varied with the circuit and host load.

Three providers shared the work, but completion took 0.407 seconds longer at the median than with just the publisher. Time to first text was nearly unchanged. These trials show distribution across holders and continued availability. They do not establish that adding peers speeds up each download. None of these runs triggered the reduced resource limits.

The two additional holders first had to receive the page. Together their setup downloads cost 985,742 bytes at the receiving VMs with binary framing (1,297,146 with text). Those downloads happen once per copy. These counters do not measure total network-wide traffic. Each reader still needs the full page.

After the original publisher stopped sharing, a fresh request fetched the same page from the other two holders, with both contributing. The reader verified the first text at 0.794 seconds and the full page at 2.938 seconds with 500,066 combined bytes. After the reader cleared the page and both remaining providers stopped sharing, it saw zero offers while still connected to all three neighbors. This was a withdrawal before the request. A separate automated test exercises recovery from a stalled transfer.

### Who served the bytes?

The [provider totals](global-providers.csv) come from local sent-block counters on each machine before and after three reader downloads per stage. Each stage delivered 1,377,408 bytes of useful page data to the reader. These counters represent application bytes before compression and Tor overhead. They exclude the separate transfers used to make the extra copies. A dropped or retried block can increase this count.

| Providers | Publisher bytes | First replica | Second replica | Publisher share |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1377408 | 0 | 0 | 100.0% |
| 2 | 819584 | 557824 | 0 | 59.5% |
| 3 | 638976 | 492672 | 245760 | 46.4% |

The result measures how the original publisher's upload work changed. Repeated demand can spread those costs over more readers. A faster single provider can finish ahead of a mixed group.

## Three simultaneous readers

A separate five-guest group exercised the final provider limit. All five saw four direct neighbors after 80 to 97 seconds from their respective probe starts. The reader now counts suppliers with outstanding requests when it refills a partly completed batch. Previously a fourth supplier could be contacted unnecessarily. A local eight-neighbor regression test reproduces the partial reply, checks the three-source and two-source limits and replaces a disconnected source.

Guest 2 published the same page. Guests 1, 3 and 4 opened fresh copies together, cleared them, then waited at least eleven seconds before the next round. The host sent the three fixed triggers in one batch. Each guest measured its own click and render. After three rounds, guest 5 downloaded and shared a verified copy. The same three readers repeated the test. No browser history or Tor circuits were shared.

[Five-guest observations](global-demand.csv) include the preparation transfers. The figures below exclude those transfers. The last reader column is the median of the slowest duration in each round. Traffic counts both directions at the receiving VM. Medians across readers give equal weight to each of nine deliveries per stage.

| Providers | Deliveries | Readable s | Complete s | Last reader s | Bytes per reader |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 9/9 | 1.007 | 11.941 | 12.072 | 514246 |
| 2 | 9/9 | 0.752 | 2.639 | 2.814 | 503370 |

The median completion time fell by 77.9% when the second provider joined. In the first two rounds with two providers, all six deliveries finished in 2.417 to 2.814 seconds. In the third round one reader finished in 2.639 seconds and two needed 12.129 and 12.379 seconds. Both of those readers reported reduced resource limits at completion. We did not record enough resource data to assign the cause of those delays.

The fixture has 29 blocks. Three simultaneous downloads need 87 blocks. One unconstrained sender can serve at most 72 blocks in a ten-second window. With two senders that limit applies separately to each. This is a test of sharing limited upload capacity under demand. It cannot predict a multiplier for other page sizes, public websites or other Tor circuits.

The [upload counters](global-demand-providers.csv) show that over the nine reads with one source the publisher served 4,132,224 application bytes. With two sources it served 2,722,048 bytes (65.9%) and the volunteer served 1,410,176 (34.1%). This excludes the 459,136 bytes sent to set up that copy. The setup took 4.857 seconds and cost 501,654 bytes at guest 5. Combined reader traffic for the nine visits went from 4,700,114 to 4,650,976 bytes. Counting the extra copy brings the latter to 5,152,630 bytes across receiving VMs. This test saved time and split the work while spending more bandwidth overall.

### Four available copies on a busy host

Finally, guests 3 and 4 also verified and offered the page. Guest 1 then completed three single-reader transfers with four available providers. Its first text times were 0.810, 0.756 and 3.342 seconds. Completion took 5.277, 6.949 and 11.359 seconds. Median traffic was 514,934 bytes. The receiving VM reported reduced limits at the end of every run. These observations are from a separate group under different host load and cannot be compared directly with the earlier one-reader series.

All four sent some useful data over the course of each transfer. The limit is on providers with outstanding requests at the same time. When a provider runs out of its allowance, disconnects or stalls, another can take its place. Each contacted provider can observe requests for that publication. The VM probe records cumulative contributors. The automated test checks the simultaneous limit on each refill.

## Method and limits

Each group ran in its own temporary Global discovery namespace on real Tor with disposable identities. No publication reached the production discovery network. Each group used four or five fresh diskless QEMU/KVM guests on one host, each with two virtual CPUs, 1,792 MiB and an independent Tor client. For the browser comparisons one guest started alone. Another joined at each subsequent stage. Both of the original two measured pages, in opposite orders, starting a new browser at each stage. Later stages use a warmer Tor client. Identity, circuit quality, other guest traffic and host load varied between trials. The host also built software during part of the intermediate run. The stages ran in increasing order. The small fixture, three rounds per provider count and a maximum of three simultaneous readers cannot predict performance for a large population. The five-guest run also placed more pressure on host memory. One host control connection timed out before the third simultaneous batch. The guest logs confirmed it had sent no downloads. The batch was then started successfully.

The base ISO was MeshTor OS 0.6.2 amd64, SHA-256 `05e94fa28093bbf921e6fc3c2242358045320321b53b00150549c8e37bf72018`. Temporary initramfs overlays applied the same [pending navigation fix](onion-navigation.md) to both sides of this comparison, plus only the Global changes to the updated guests. Other desktop work in progress was excluded. Application data was in guest RAM. Measurements used the normal no-persistence desktop with images and JavaScript on. The browser module hash was `cc1de357136dec1bcd0b5a9261dde2a51b0a5123f298e620195709410b89ff83`.

The web baseline used the ISO transport. The intermediate build used the Global page feature with text-encoded payloads (`81d6a8bb3e7c3b8bb43ad7d9d34e3265b3f6e3322ad0010f88b3158c2b43893e`). An additional group of four measured that format for shared pages. The final four-guest group used the compact binary transport (`a6ded8a7bb7ee665f798674f762b637311e879021c8ca75233a266a75f321877`) for both experiments. Two preliminary boots that failed to collect measurements due to overlay naming and serial output configuration were excluded. Their results were never used.

The five-guest follow-up used the same binary and included a scheduling fix when the number of offers exceeds the active provider limit. The four-guest tests of the 29-piece page never exceeded that limit. The earlier and updated bulletin module SHA-256 values were `e754f9fe9334dcb3af0f1b06ee045072b5d07218eff8d4284553547d517b3d02` and `aae84b87cd367a0d669388f95c81144e40a78bafd2fe45a97f0511b43bbe20dd`.

### Reproduction

Run `python3 -B tests/global_report.py` from the project to summarize the browser, transfer and demand CSVs. The [guest coordinator](../tests/global_vm.py) uses [the web probe](../tests/web_launch.py) and [its WebKit helpers](../tests/web_vm.py). It contains synthetic test data and must stay outside published images.

For a live run use isolated disposable overlays with the three scripts in the same directory on the guest import path. The probe expects the command-line flag `meshtor.discoverytest`, SMBIOS product names `MTScale1` through `MTScale4`, and a temporary `/etc/systemd/system/meshtor.service.d/qa.conf` with `WorkingDirectory=/run/meshtor`, `Environment=MT_OFFSET=17652` and `Environment=MT_LAB=scale-<fresh random group value>` under `[Service]`. Use the same random value only inside one isolated group. This keeps the browser on its normal local control socket while moving the lab listeners and discovery namespace. No additional DNS or proxy service was configured.

Run `python3 -B tests/global_vm.py --disposable` in the unprivileged desktop session with numeric results directed to a private QA serial output. Add the next guest when the existing readers report `web-end` for the previous count. Use `--deliver` for the transfer test after the browser stages, or `--deliver-only` for a separate transfer group. Reserve a local, access-controlled virtual serial input at `/dev/ttyS2` in those test environments. It accepts only the fixed test commands below.

After all four report ready, command 4 on guest 2 publishes the fixture through the page editor. On guest 1, commands 1, 2 and 3 fetch after seeing that many offers. Command 6 clears the selected copy. Run three trials at each count, clearing between them. Command 5 on guest 3 and later guest 4 gets and then explicitly shares a copy. Leave at least eleven seconds between completed downloads and the next trial so a previous request window does not carry over. Command 7 reports numeric counters. Command 8 stops sharing. Command 9 ends the probe. Use no personal data, browser profiles or real login sessions. Shut down and discard the guests afterward.

To repeat the concurrent run, use five guests with product names through `MTScale5` and `--deliver-only --four-neighbors`. After all are ready, publish on guest 2. Send command 1 together to guests 1, 3 and 4. Clear those three copies and wait at least eleven seconds after each round. After three rounds, relay with command 5 on guest 5 and repeat the three rounds using command 2. To check the limit, also relay on guests 3 and 4, check for four offers of the same ID on guest 1 and use command 3 there. Capture status before and after the stages. End and discard this group as above.
