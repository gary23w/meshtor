# First visits and Global subscriptions over live Tor

The largest measured gain was on a participating site with a user-selected pack already in memory. The browser still retrieved the page over Tor and checked the live site's approval. Ordinary public pages showed no reliable first-text improvement. See [how to use the feature](site-images.md).

## Tor Project first visits

The first two groups used four guests and a full mesh. Each row has six fresh visits, all with verified content, expected browser settings and an ephemeral sandbox. In these groups the six independent egress checks per build all confirmed Tor.

| Site | Build | Readable | Load complete | Bytes through readable | Bytes through completion |
|---|---|---:|---:|---:|---:|
| HTTPS | Before | 0.927 s | 5.292 s | 22,497 | 1,373,606 |
| HTTPS | After | 1.065 s | 5.222 s | 22,963 | 1,389,461 |
| Onion | Before | 3.131 s | 7.167 s | 62,074 | 1,356,158 |
| Onion | After | 3.600 s | 9.366 s | 61,581 | 1,355,590 |

The initial comparison did not establish a faster ordinary first page. The median wait for the confirmed onion stream rose from 2.507 s to 3.248 s. Time from release of the stream to readable text fell from 441 ms to 406 ms. One baseline onion visit took 43.284 s to become readable. Its absence in the second group is insufficient evidence of a tail latency improvement.

The [gateway](../src/gateway.rs) reserves recovery time for a stalled initial route. A pending optimistic HTTPS setup gets eight seconds on its first attempt. An initial onion rendezvous gets twelve. The existing 45-second outer deadline, exact destination, isolation group and single sequential retry budget remain in force. A successful optimistic setup may still have to wait for an exit or TLS. No HTTP request is replayed. Only after a user submits an onion address can a script-enabled ordinary tab start an empty isolated renderer while it waits. This does not prefetch a site, share a Tor circuit between users or make a second connection in parallel.

## A first visit to a participating onion site

| Route | Successful visits | Readable | Complete | Median reader bytes through completion |
|---|---:|---:|---:|---:|
| Origin only, before | 6/6 | 3.542 s | 10.202 s | 654,815 |
| Origin only, after | 6/6 | 4.313 s | 9.939 s | 656,818 |
| Prepared pack, initial UI | 19/19 | 5.590 s | 5.596 s | 73,774 |
| Prepared pack, final UI | 17/17 | 3.458 s | 3.455 s | 48,014 |

For this controlled page the final prepared visits used **92.7% fewer reader bytes** and finished **65.2% sooner** than the updated origin-only control. The public site still had to answer over Tor. This is a result for five large background images and one small approved style. A saved pack cannot accelerate unrelated HTML, dynamic data or login pages. The final prepared visits ranged from 2.302 to 7.691 seconds through completion. A separate initial-UI visit took 10.989 seconds. Readable can be sampled a few milliseconds after WebKit finishes because the observation is asynchronous.

These comparisons exclude subscription setup. The service and page stayed the same across groups, but the circuits, time of day and guest background activity varied. The faster refresh affects how quickly the user can open the copy. The browser did not change between the two prepared groups. Do not attribute a change in page rendering speed between those groups to the UI timer.

## How providers affect setup

The mixed pack held **511,442 bytes**. One publisher supplied it, then a second and a third guest deliberately volunteered verified copies. The same reader unsubscribed and resubscribed for three cold transfers per level. The second reader held a copy across visits. Timing started on confirmation and ended at the visible open button. Every primary transfer received verified blocks from exactly the listed number of contributors.

| Contributors | Setup before UI adjustment | Final setup median | Final setup range | Final setup bytes |
|---:|---:|---:|---:|---:|
| 1 | 4.343 s | 2.968 s | 2.851–3.410 s | 629,284 |
| 2 | 4.366 s | 2.486 s | 2.385–4.111 s | 630,306 |
| 3 | 4.362 s | 2.545 s | 2.358–2.851 s | 627,276 |

The quickest median was two providers, about 16% faster than one. Three was within 59 ms of two. These samples are small. They show no linear scaling or meaningful reduction in the number of bytes a reader needs as providers join.

### A first visit with no saved copy

Each row combines each measured setup with its own immediately following reader visit, then takes the median of the sums. Human selection time and time to launch the next browser are excluded.

| Contributors | Pairs | Setup plus readable | Setup plus complete | Combined reader bytes |
|---:|---:|---:|---:|---:|
| 1 | 3 | 5.726 s | 5.733 s | 670,284 |
| 2 | 3 | 6.149 s | 6.155 s | 662,550 |
| 3 | 2 | 7.155 s | 7.161 s | 712,934 |

**For a single visit, setup cost more bytes and delayed first text relative to opening the origin directly.** The benefit is strongest when the user already chose to prepare a pack or reuses it before expiry. Keep normal browsing independent. Subscriptions should stay optional. Sender costs and subsequent updates also matter.

The separate baseline PNG transfer controlled for the original two-image, 400,775-byte payload. It took 2.786, 2.219 and 2.435 seconds with one, two and three verified contributors respectively. These timings concern a different pack and retrieval UI. They are not a matched before/after comparison with the mixed pack.

## What changed during testing

- Direct transfers retain the existing limit of three active suppliers. For large transfers the reader can increase its request window from eight to twelve blocks once two sources return verified data. Reduced-resource mode keeps the smaller four-block, two-provider limit. A mesh of many peers does not mean every peer is queried.
- The first subscription series measured the time until the button actually appeared. Its medians were 4.343, 4.366 and 4.362 seconds for one, two and three contributors. The UI was on a 2.2-second idle refresh. A separate four-guest group tested the final portal, which checks shortly after consent and refreshes every 120 ms during an active transfer. Idle and hidden tabs keep their slower refresh schedule.
- In that first series a guest with only two direct neighbors had no offer from the original publisher within 24 seconds. The test recorded that miss before any transfer started. Another reader explicitly shared its copy. The guest then acquired the pack from one contributor and became a third provider. Having peers is insufficient unless at least one direct neighbor offers the selected pack.
- With browsers closed, both subscribed guests accepted signed revision 2 after the publisher cleared and republished the pack. The next visits rendered five local images and the restricted style. The service then omitted its approval header. Both readers used five origin images and the ordinary heading color even though they still held the pack. Their complete visits transferred 639,446 and 680,056 bytes.

## Test design

- Four diskless KVM guests per group on one Windows/WSL host, two vCPUs and 1,408 MiB each. They ran separate Tor clients and meshed automatically in isolated QA discovery groups. No public test listing or web exit was provided. A disposable v3 onion service served a controlled public page through a Unix socket. No user sessions, credentials, packet captures, real search strings or private onion addresses were used.
- Both builds used temporary RAM overlays on the same MeshTor OS 0.6.2 amd64 image, SHA-256 `05e94fa28093bbf921e6fc3c2242358045320321b53b00150549c8e37bf72018`. The baseline already included the earlier Global discovery and PNG work. Desktop, graphics and discovery were held constant. The results cover the tested overlays. They do not certify a separate release ISO.
- The [guest coordinator](../tests/speed_vm.py) launched a fresh MeshTor Web process and ephemeral sandboxed site context per visit. The Tor client and peers remained up. A first visit here starts at address submission or a click on a saved pack. Boot, Tor bootstrap, browser application startup and time spent selecting a pack are outside this timer.
- Two readers each visited the Tor Project's HTTPS and onion homepages in three rounds. Each reader alternated the order, opposite the other reader. Separate Tor checks verified the egress response. The [browser probe](../tests/web_launch.py) checked content and settings. Readable means the first observation of 40 laid-out, visible text characters intersecting the viewport. This approximates readability and is separate from WebKit's load completion.
- [The temporary publisher](../tests/speed_origin.py) served two PNGs, a WebP, a JPEG and an AVIF. The HTML used CSS fallback URLs. A separate restricted style in the signed pack changed the headline. The [asset probe](../tests/assets_visit.py) checked exact HTML, computed CSS, ephemeral sandbox settings and all five colored regions in the rendered guest window. The probes emit numeric outcomes only.
- Traffic is the sum of received and sent bytes across non-loopback guest interfaces over each timed window. It includes Tor overhead and incidental mesh activity. Values are medians of per-trial totals, rounded in the tables. They measure reader traffic, not network-wide savings. A sender also has to upload. No packet inspection was used.
- The first scaling pilot parsed a size field as a contributor count, and a host-side acknowledgement deadline elapsed after one successful clear. Its timing rows remain labeled `pilot` and are excluded from provider comparisons. Four fresh baseline guests repeated the full scaling series with an explicit contributor check. No page visit was dropped for being slow.

## Reproduction and limits

[Download the numeric observations](first-visit.csv). Run `python3 -I -B tests/first_visit_report.py` for the medians. The rows distinguish the original group (`base`), repeated PNG measurements (`again`), first implementation (`candidate`) and faster UI (`redo`). The `tor` label is a Tor egress check. The `seed` rows are relay preparation. `subscribe2` is an additional reader's independent initial subscription. A `saved` stage of zero is that reader's initial visit. Blank fields are unavailable or inapplicable. A negative readable time means no observation. No IP addresses, destinations, payloads, identity material or host history appear in the CSV.

WSL lost its control connection after the final three-contributor setup. Recovered guest logs confirm the last pair of visits never started. The setup is included in the setup table and omitted from the paired calculation. The 17 observed final visits are the second reader's initial visit plus eight pairs of visits. All 133 numeric observation rows were cross-checked against the guest logs. The separate final PNG repeat and extra simultaneous old/new trials could not be completed. The original public before/after rounds were sequential. This experiment varies the number of actual providers on four guests. It cannot establish how a large deployment will behave.

| Tested file | SHA-256 |
|---|---|
| Baseline Global executable | `749fd149b74f7e9cfc4cf9511e68cdc0c379f36a334603afaebf47def99d732e` |
| Updated Global executable | `ff61c8ee09e51b37668fb3d3607241df0710c2d74bcdc55a6f2a82983c08c1bf` |
| Baseline web.py | `8937dc4d5e925363b15c74d27fb2964382e650d31cfee99f00eb2c6cb1f41c4f` |
| Updated web.py | `bb7aababcd18518fb76e3b6b11dedcc01a2c9791d26e3b3d90f7cd9a7cff8933` |
| Final subscriptions.py | `b248d9db968977baeac0d4749c57b800d3ab8dc576401dc890b8b514a30a5405` |
| Final browser/app.js | `de7c455bd3978c8d242ba3098e11e6e3bfc398f8525a30ccc39bba6981f30176` |

## Rechecking a release image

Build with the project's manual build and assembly steps. Check the final image separately with `python3 -I -B tools/garrett_release.py verify <iso>`. Confirm the SquashFS includes `asset_formats.py`, `subscriptions.py`, `webassets.py`, `bulletins.py`, the portal UI and the rebuilt `live` executable under `/usr/local/lib/meshtor`. Do not ship test triggers, the fixtures, lab identity, keys or QA service overrides.

Use disposable diskless guests, a private test discovery group and a temporary v3 service for the controlled publisher. To use the automated fixtures, generate the three encoder samples with `tests/speed_origin.py --generate` in an isolated copy of its directory. Start the fixture in that directory with `hs/hostname` for the disposable service and Tor forwarding to the Unix socket `web.sock`. The browser probe needs copies of the exact same fixtures and the public test hostname, never the onion private key.

1. Start two readers on Global. Open MeshTor Web, submit the public Tor Project HTTPS and built-in onion URLs, and verify visible content in both. The Tor check endpoint should report a Tor exit. Keep personal profiles out of these tests.
2. On a publisher, choose **Share site assets**, enable **Offer updates** and announce the five images in the order PNG, PNG, WebP, JPEG, AVIF followed by the restricted stylesheet. Confirm the live origin serves the calculated v2 header. Choose **Subscribe** on a reader and confirm the data limit. Close Web during the transfer. Reopen Discover, check **Ready**, then choose **Open with assets** and confirm all five colors and green heading.
3. Republish the same origin with updates enabled. Verify the revision advances without opening the site. Withdraw the live header and reopen from the subscription. Verify the normal images load and the heading uses the original color. Unsubscribe and verify the copy disappears. Check a fresh address-bar visit still uses normal asset URLs.
4. Have two additional peers explicitly retrieve and share the same signed pack. Repeat with one, two and three available providers. Confirm contributor counts, the transfer limits, no automatic sharing and clearing when switching Internets. The numeric triggers in the test-only coordinator require an external disposable-guest harness. They are absent from an ordinary release boot.
