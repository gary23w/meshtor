# MeshTor Web reading preview

This is the local, unsigned 0.6.0 reading build for x86-64. The public 0.5.0 release predates these changes. See [daily desktop](daily-desktop.md) for the browser controls and the scope of the Garrett integration.

The locally built ISO is `meshtor-os-0.6.0-reading-amd64.iso` (1,088,290,816 bytes). The SHA-256 below identifies that file. A fresh build can differ. This checksum does not provide an independent signature.

```text
4f37a60da9e18e1ce288e6e9436e5b64288292c930b2ff84d8457f45e64a5c69
```

## What readers can do

Open the browser, enter an HTTPS or v3 onion address, and press Enter. Images and scripts are on by default in regular tabs. F10 opens page settings. Ordinary navigation works with zero peers when the Tor gateway and the selected Internet permit web access. The browser never asks peers which URLs they have visited.

To share a document, create or select an Internet over Tor. Its owner can choose **Publish public text**, paste up to 256 KiB of plain UTF-8 text, add an optional public link, and confirm the right to distribute it. One copy is available per Internet at a time. Publishing a replacement ends consent to fetch or share the old version. Withdrawing stops future requests to the owner. Recipients can keep anything already delivered.

1. A member can choose **Read from peers**. This downloads the entire document. The readable part appears as soon as its first verified blocks arrive. It can be read again from memory.
2. **Share verified copy** is a separate choice available only after verification completes. It sends data to other members who request it. **Stop sharing** keeps the local copy. **Clear copy** discards it. Closing a browser tab leaves the local service running.
3. **Open live site** shows the full address for review when web access is allowed. Confirm to open the website through Tor immediately, even if the copy is unavailable. If verified text is already visible, the browser can show a short, labelled excerpt while connecting. It disappears on redirect, commit, cancellation or failure.

The feature is unavailable on Global's shared home page and in Offline LAN mode. A user-created Internet reached from Global can offer copies. The default boot still participates in Global discovery. Choose **Private networks only** at boot for an invitation-only session without Global discovery.

## Six changes and their boundaries

| Change | Implementation |
| --- | --- |
| Verified replication | The owner signs the Internet ID, title, optional link, length, expiry, ordered SHA-256 block digests, revision and the visitor's fresh challenge with the existing Ed25519 Internet key. A reader needs a fresh owner response to accept an index. |
| Source selection | The owner and willing replicas advertise availability on existing direct room connections. Delivery samples update an in-memory latency estimate. Faster responders get missing work first. A bad block removes its source from the current attempt. |
| Parallel retrieval | Fetch up to 16 outstanding 8 KiB blocks across at most three sources. Keep documents of four blocks or fewer on one source. Bound each request to four blocks, each block to three attempts per explicit sync, each sync to 60 seconds and serving to 48 blocks per neighbor per ten seconds. |
| Immediate origin access | The [gateway](../src/gateway.rs) overlaps initial Tor stream setup with WebKit startup. Only a submitted host and its standard port can claim that single-use stream. An unclaimed offer expires after eight seconds. The separate live action never queues behind peer discovery. |
| Internet-specific cache | A single [room object](../rootfs/usr/local/lib/meshtor/editions.py) owns the copy in memory, scoped to the Internet's signing key and exact signed revision. Leaving, replacing the room, changing web permission, expiry or an authenticated withdrawal clears data and consent. The maximum publication lifetime is one hour. Profile saving excludes the copy. |
| Progressive display | Only consecutive, size-checked and digest-verified blocks reach the plain-text view. The decoder holds incomplete UTF-8 characters. Page updates request just the new suffix. The [browser](../rootfs/usr/local/lib/meshtor/web.py) keeps excerpts outside the remote site's WebKit context. |

### Privacy limits

- The owner signature authenticates the selected Internet's key. Check the owner ID through an independent channel. Anyone may create a similar-looking Internet. The optional address is a claim by the owner. Check the address before trusting it.
- The title, optional link, timing, size and block hashes are available to members. A serving peer can associate a request with the requesting peer and recognize the document. Treat this as public publishing. Avoid personal data, secret paths and links containing tokens. Credentials, queries and fragments are rejected in the link field. A malicious member can save, delay or withhold data.
- The service never imports web responses into the shared copy. Browser URLs, account traffic, cookies, forms, website scripts and personalized pages stay out of this protocol. There is no shared TLS termination, UDP discovery, new web exit, direct DNS fallback or new certificate authority. If Tor is unavailable, public browsing remains unavailable.
- Withdrawal is learned on a fresh owner response, normally at the next front-page refresh. Disconnected recipients may keep verified data until expiry. Clearing drops references in MeshTor. It cannot erase screenshots, exported text or other users' independently retained copies.
- These changes do not confer Tor Browser's fingerprint resistance or guarantee anonymity. See [web privacy](web-privacy-preview.md) and the [browser defaults](daily-desktop.md).

## Live Tor measurements

These are observations on one host, with independent live Tor clients in fresh, diskless QEMU/KVM guests. Each standard guest had 2 vCPUs, 2,304 MiB of RAM, VirtIO graphics, a distinct virtual NIC and a private-only boot. Test media used disposable keys and a local timing harness. They were separate from the clean ISO. No test accounts or user browsing history were used.

The baseline used the 0.6.0 daily filesystem and gateway. The primary after runs used the new gateway and browser with the reading feature idle. The cross-check added the optional waiting excerpt. Later changes to the reading view and its transfer scheduler were exercised separately. Each guest first waited for the requested number of direct peers, up to 190 seconds. A guest without quorum did not enter the browsing measurement. A real user can browse without waiting. This experiment controls for peer count and does not test Global discovery.

[Per-guest samples](reading-samples.csv) record activation to the first 40 characters of laid-out, on-screen text and to WebKit completion. The isolated probe checks at commit and approximately every 95 ms after that. This is a proxy for readability. It may count navigation labels and is not a pixel-paint or comprehension test. Only validated pages contribute times. The Tor check is a separate navigation. It verifies that request, without proving the route of every other request. The site sessions are ephemeral and sandboxed.

### First comparison

| Direct peers per guest | Debian HTTPS before → after | Tor Project onion before → after | Verified loads before → after |
| ---: | ---: | ---: | ---: |
| 0 | 2.69 → 4.11 s | 4.36 → 3.59 s | 6/6 → 6/6 |
| 1 | 7.21 → 2.04 s | 2.99 → 2.94 s | 3/4 → 4/4 |
| 2 | 3.17 → 2.79 s | 3.52 → 3.25 s | 6/6 → 6/6 |
| 3 | 6.58 → 5.68 s | 4.08 → 3.30 s | 3/4 → 8/8 |

Median readable text on Debian went from **3.77 to 3.50 s** across successful runs and full completion from 8.75 to 7.34 s. On the Tor Project onion site, readable text went from **3.82 to 3.27 s** and completion from 9.01 to 8.07 s. The first set verified 18 of 20 attempted pages before and 24 of 24 after. Two of four baseline guests in the three-peer group reached only two neighbors before timeout. The other two loaded pages. Each baseline row with one failed Debian request has just one successful Debian observation. All 22 completed browser runs passed their independent Tor check.

These cohorts are small, uneven, sequential and subject to Tor and host load variation. More peers did not consistently improve ordinary loads. The clearest counterexample is the slower zero-peer Debian run after the change. Four guests also compete for CPU and bandwidth. Do not use the pooled medians as a prediction or causal estimate.

### Second comparison

Two guests each had one peer. One opened the Tor Project HTTPS site first and Debian's onion site last, and the other ran that order in reverse. Both ran the Tor check between pages. All eight page attempts and four Tor checks succeeded across the two builds.

| Site | Median readable text before → after | Median completion before → after |
| --- | ---: | ---: |
| Tor Project HTTPS | 1.83 → 1.87 s | 7.71 → 6.89 s |
| Debian onion | 5.96 → 7.62 s | 33.30 → 43.32 s |

Across **both** comparisons there were 22 successful page loads out of 24 attempted before and 28 out of 28 after. All 26 Tor checks succeeded. Pooling the two sites per protocol gives 2.93 → 3.21 s for readable HTTPS and 4.18 → 3.44 s for readable onion content. The sample mix changed with failures and peer availability. The nearest-rank p95 for readable text was 7.21 → 5.97 s over HTTPS and 7.30 → 8.22 s over onion. With 10 to 14 successes per cell these are simply maxima. Each group needs more trials before drawing conclusions about tails.

### Lower-memory check

A separate pair with 1,536 MiB per VM ran the final code, stayed linked to one another and passed both Tor checks. Debian HTTPS reached readable text in 1.48 and 1.47 seconds. The Tor Project onion site took 3.20 and 2.82 seconds. The address field acquired focus in 127 and 132 ms from the test process starting. These four loads were outside the comparison above. This is a compatibility check on a smaller VM, without a matching lower-memory baseline.

### Publisher-approved text

The reader joined a private Internet and waited for a fresh signed index and the target number of providers. The owner published a synthetic 131,064-byte public text fixture. Each replica downloaded and verified it before opting in to serve it. The reader used **Read from peers** three times, clearing its local copy between trials. The probe checked that the complete result matched the source, counted providers that actually contributed verified blocks, reopened the portal for a warm read and tested the optional live link. A cold read here means an empty reader cache on an established mesh. A warm read includes reloading the local portal. Neither includes boot, discovery or seeding. These are different measurements from loading a live website.

The daily build had no production reading-copy path. Its [older test-only CSS experiment](peer-loading.md) was rerun on three guests. Median WebKit completion was 935 ms from the publisher and 1,128 ms using the fixed split. That experiment waited for every CSS block and had no visible text probe. We did not treat it as a time-to-readable baseline. An early production implementation with four-block batches took 1,059 ms to first text and 4,366 ms to completion with one provider. This led to the pipelined scheduler.

### What changed with more providers

The [copy samples](reading-transfers.csv) include trial numbers, actual contributors, warm reads, machine load and traffic. The comparison below uses the same scheduler for each row. Each row represents three cold reads on one established mesh. Repeated observations on the same path are correlated.

| Actual providers | VMs | Wait for target peers at reader | First text, median | Full copy, median | Warm reopen, median |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 23.3 s | 597 ms | 1,596 ms | 123 ms |
| 2 | 3 | 68.7 s | 667 ms | 6,206 ms | 191 ms |
| 3 | 4 | 66.9 s | 683 ms | 1,325 ms | 251 ms |

The last block can dominate completion. In an earlier pilot the two-provider median was 1,221 ms and the three-provider median was 3,215 ms. One two-guest pilot failed to form a link in 190 seconds, so neither guest started a transfer. Discovery and publication can outweigh the entire transfer. **An additional replica can help, but a higher peer count alone did not make text appear sooner.**

The two-provider outlier led to a change in the scheduler. When a provider stops responding and another has delivered verified blocks and finished its queue, the reader can move up to eight outstanding blocks to an available provider once per sync. It still accepts the original if it arrives first and verifies correctly. This can spend extra bandwidth. A fresh pair of providers on the revised build delivered text in 590 ms and completed in 1,067 ms at the median. The circuit and peers also changed. That result cannot isolate the effect of the retry policy.

The nine comparison reads used 203,808–208,932 received bytes per 131,064-byte document and 10–32% guest CPU during the timed interval. These numbers include other activity in the reader VM. They exclude the cost of making the original replica, sending data from the other VMs and traffic at Tor relays. Base64 and the transport add overhead. These tests do not demonstrate a net bandwidth saving. Some checks overlapped other disposable guests on the same host.

The three-guest fault test used 1,536 MiB per guest. Two providers advertised the fixture. One replica intentionally ignored every block request. The reader asserted exactly **one** contributor, checked the bytes and reopened the result on all three trials. Median first text was 694 ms and median completion was 2,620 ms. The live site opened through Tor and the native excerpt cleared. A preliminary fault injection was lost on reconnect and showed two contributors. Those rows are labelled `discarded-fault-test` and excluded from the silent-provider result. The corrected test installs the fault for the disposable process's lifetime.

### Browser control checks

The clean ISO's extracted gateway, browser, portal, package manifest, initial groups, boot menu and desktop launcher matched the production inputs. A no-NIC boot reached the desktop with direct access marked blocked. The instrumented ISO carries the same production code with a temporary private-room hook and probes. The local suites passed 370 Rust and 77 Python tests.

Two attempts to run the original example-domain browser probe stopped at an unverified response. The first passed all four preliminary pages. The second passed the Tor check and onion page but failed the example and repeat validations. There is no evidence here identifying the cause of those responses. An independent pass using the Tor Project check service and HTTPS site completed. It exercised the sandbox and ephemeral site contexts, script blocking, separation of the local bridge, storage reset, viewport, timezone, language, retry, redirect handling, disallowed requests and closure of a held stream on an Internet switch. The old generation could no longer open a route. The checks cover these specific functions. They do not establish anonymity.

## How to reproduce the checks

Use the test code in this tree for both the daily baseline and the candidate. Use a fresh overlay per cohort. Keep all test keys, serial logs and instrumented ISOs in private temporary storage. Never distribute them. The [overlay](../tests/peer_web_overlay.sh) intentionally gives the disposable guests a common test key. It is separate from the production build.

1. For a private test build, use a separate staging tree with the normal configured root, kernel, initrd and boot configuration. In that temporary staging directory, set `src` to the source checkout and run `bash "$src/tests/peer_web_overlay.sh" --disposable` before compressing the filesystem. Use a fresh uninstalled live session and the private-only boot option. Keep the local firewall, WebKit sandbox and normal Tor client in place.
2. Start diskless guests with distinct virtual NICs. Set the SMBIOS product with `-smbios type=1,product=Speed2-1` for guest one in a three-guest group. Repeat with `Speed2-2` and `Speed2-3`. On each guest run `python3 -I -B /usr/local/lib/meshtor/peer_web_vm.py --disposable` as the desktop user. The benchmark used a temporary desktop startup hook and collected only test markers over a guest serial port. The hook and serial access are unnecessary for a manual run.
3. Use `Speed0-N` for independent guests without a room, then `Speed1-N` to `Speed3-N` for two to four guests. The number before the hyphen is the target count of direct neighbors. The final number is the guest index starting at one. The [guest harness](../tests/peer_web_vm.py) samples counts before testing, after each navigation and at the end. The [browser probe](../tests/web_launch.py) reports numeric startup, activation, commit and readable-text timings. It does not record addresses, DOM text, exit IPs, peer IDs or browsing history.
4. `Cross1-1` and `Cross1-2` use the second pair of sites in opposite orders. `Guard0-1` runs the [live browser controls](../tests/web_vm.py) in one independent guest. `Books1-N` through `Books3-N` test [shared copies](../tests/books_vm.py) with the owner first, the reader last and any intermediate guests acting as replicas. Use `Slow2-N` with three guests for a silent second provider. This test-only variant suppresses block delivery on guest two and fails if both providers contribute. Leave the guests running until the reader finishes, including after the owner probe exits.
5. Stop the disposable guests and remove their private test media. For a clean local build use the regular [build instructions](../README.md) without the test overlay. Verify the checksum and check the image for the absence of test hooks and credentials.
