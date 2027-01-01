# Browsing and transfers over Tor

[Desktop guide](desktop.md#back-forward-and-home) · [Privacy](privacy.md) · [Test index](testing.md)

These results cover a local development build after 0.6.8. The published 0.6.8 image is unchanged.

## What should feel different

- **Opening a site.** Repeating the same address during initial setup or before the submitted GET commits keeps the original request running. After 1.2 seconds on a blank tab, you can choose **Stop** or **Skip images**. The latter keeps the connection, scripts and forms. Press **Ctrl+I** to bring images back. The notice disappears as the page opens.
- **Going back.** WebKit can restore eligible pages in memory while the tab stays on one site. A page may still need to reload. New sessions and site changes discard the view. The [privacy guide](privacy.md) lists the exceptions.
- **Loading several resources.** When ordinary Global HTTPS connections fail together during setup, up to six can use the same replacement isolation group. Each gets at most one sequential retry within its original deadline. An explicit refusal stops. This works before Web sends any browser data. Running requests stay on their original streams.
- **Sharing bandwidth.** A Global download can ask the local peer download scheduler to ease off as soon as 64 KiB has arrived on a connection. This covers onion sites too. The hint expires five seconds after its last refresh. An onion download keeps its existing route. A peer can send up to four already queued frames together before flushing, without waiting to fill a batch. Control messages keep their own flush.

## What we measured

The comparison uses diskless 2 GiB guests with three virtual CPUs. We checked the installed browser and gateway against the development image. The fixture is a disposable onion service with a one-second image delay, two pages and a cache policy requiring revalidation. The test checks the browser's `pageshow.persisted` signal in addition to timing navigation. It never sends a form to the public sites.

A controlled failure of six parallel HTTPS setups recovered **one of six** connections before the shared retry change and **six of six** afterward. The [regression test](../src/gateway.rs) checks the exact sequence for each connection and verifies a single route change. That result is for simulated transport failures. It does not predict the success rate of public sites.

### Returning to a page

| Same fixture, images enabled | Back | Forward | Back | Forward | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| Published 0.6.8 | 1,787 ms | 715 ms | 1,852 ms | 419 ms | 1,251 ms |
| Development image | 135 ms | 228 ms | 24 ms | 23 ms | 80 ms |

All four visits in the development image restored a live page. The published image reloaded each one. Both retained the typed value. Both restored the list of eligible addresses that Web uses after leaving the site. A second development run with **Skip images** kept the connection and the draft when images came back. It fetched one resource on first load instead of two. A fresh visit to the page marked `no-store` disabled restoration and fetched that page again.

On the development image the button worked at 3.22 seconds while the image was still loading. The page finished at 4.84 seconds. The test also followed a real link, loaded new content using JavaScript, submitted a fixed test value and checked the response. We did not test a real sign-in, challenge or payment. The public pages already handled many history visits quickly on 0.6.8. The larger gain applies to visits that would otherwise reload.

### First visits

Each public trip opened a page and a second address on that site, then went Back and Forward twice. All 18 steps passed on each build. The browser checked the expected destination, title and visible text. The columns show seconds to laid-out text followed by seconds to WebKit's finished event. A visible paragraph does not prove that every control is ready.

| Site | 0.6.8 text | 0.6.8 finished | Development text | Development finished |
| --- | ---: | ---: | ---: | ---: |
| Debian HTTPS | 1.36 | 7.70 | 1.22 | 4.82 |
| Tor Project HTTPS | 1.45 | 10.55 | 0.93 | 5.80 |
| Tor Project onion | 3.47 | 11.37 | 2.88 | 7.61 |

Each row is a single pair of visits. The paths were independent, and other runs were slower.

### How much do pictures cost?

We opened the same Debian onion page in two fresh site sessions, with a Tor check between visits. On the final image, the lighter visit came first. Both pages completed.

| Automatic images | Time to text | Page finished | Guest bytes received |
| --- | ---: | ---: | ---: |
| Off | 7.67 s | 22.50 s | 219,604 |
| On | 7.29 s | 39.59 s | 2,421,908 |

The lighter visit received **91% fewer bytes**. The first text took about the same time. The setting mostly helped with the work after that. The counters include Tor overhead and other guest activity. It is a small sample and routes vary.

In an earlier comparison with the same gateway before the new **Skip images** button, the full visit came first. It took 60.32 seconds to finish with images and 12.42 seconds with automatic images off. The guest received about 2.83 MB and 96 KB respectively. The full visit overlapped a small history check.

### The longer page test

In a separate run on the final image, repeated Enter during two onion connections caused zero restarts in four presses. The Tor Project check, Debian HTTPS and the Tor Project's HTTPS and onion pages finished. **Debian's onion page missed the 52-second deadline.** It returned HTTP 200 at the correct address, with the expected title and visible text at 17.48 seconds. Eleven resources were still outstanding at the deadline. This counts as a failure in the full-load test.

We also verified a redirect across sites, a fresh route after an intentionally broken proxy, sandboxing, temporary storage, both viewport modes, blocked destinations and closure of the old connection after switching Internets. The browser checks use the installed WebKit view. They do not establish that any particular login or verification widget works.

### Transfers and failures

Each attempt started a temporary gateway with a separate Tor session. A successful run downloaded the same 1 MiB payload three times on one connection. The script measured from sending each GET until receiving the last byte and checked the SHA-256 digest. These small runs used different paths and shared a host with other tests. They measure the experience in these sessions. They cannot isolate the effect of a single networking change.

| Gateway | Setup and transfer outcome | Verified payload rates in KiB/s |
| --- | --- | --- |
| 0.6.8 | Three full runs, one setup failure, one incomplete run | 195, 203, 229 · 294, 329, 361 · 39 · 54, 43, 106 |
| Development | Two full runs, one setup failure after 39.04 s | 297, 291, 350 · 297, 323, 234 |

In the incomplete baseline run, the first download took 26.48 seconds and the connection closed before the second response. The test server had a 15-second idle timeout. We raised it to 75 seconds for the last baseline and all three final gateway runs. An earlier prototype also had a setup failure and two complete runs. We found no evidence of a universal improvement in Tor bandwidth.

Both completed runs on the final gateway signaled the reduced peer download window during the transfer, released the hint after activity ceased and closed the active socket when Web was disabled. In a separate live test, we deliberately delayed an HTTPS exchange while a peer supplied a signed Global page. The download window fell to four pending blocks. The original request completed, the next HTTPS request used a different exit and passed the Tor check in 1.47 seconds, and the full signed page verified. No test forced a live stream to change paths.

## Build and test details

The local image used the 0.6.8 filesystem, a new Linux gateway, Web and its matching destination rules, including the existing Ahmia origin change. It kept the 0.6.8 version label. Separate desktop and Studio changes were outside the image. The shared checkout passed 348 desktop tests. The release-profile Rust suite passed 403 tests.

| Artifact | SHA-256 |
| --- | --- |
| Local test ISO | `c0520b1fcc21ec60b070f7d6d2eb7937cc8bb037528aebad5503e57e8ba81125` |
| Linux gateway | `4ea077f76126d62bdcf4ae31ffdf16ad12805657875d5df994dc362d855465ee` |
| Published 0.6.8 ISO | `95f1efe2820746d044c0dae09850559989745d08700d68221d205380ae5a29a0` |

## Repeating the checks

Run only on temporary test systems. The live checks contact Tor, and the public page run contacts the listed sites. Use the Linux gateway built from this tree with `bash build.sh`. The VM should boot the matching live image. Do not run the controls test on a personal profile. It switches the test Internet.

1. On a separate test host, run `python3 -B tests/surf_origin.py`. Create a temporary Tor onion service with a fresh data directory, no SOCKS listener and `HiddenServicePort 80 127.0.0.1:19768`. Only the fixed test content should be reachable. Keep its key on that host.
2. Run the gateway tests below from the repository root on a Linux test host. Supply the disposable service's hostname file. Add `--baseline` at the end of the transfer command only when testing an older gateway that lacks the onion bandwidth hint.
3. Copy `tests/web_vm.py`, `tests/web_launch.py`, `tests/web_journey.py` and the hostname file to the disposable guest's `/tmp`. Name the hostname file `journey-host`. Use the guest commands below as the desktop user. The original 0.6.8 image needs `--baseline` for the fixture run. The optional image toggle check needs a first visit slow enough to display the connection notice. Run controls last.
4. Shut down the guest and both test services. Discard the temporary keys and state. The test scripts report aggregate timings and pass indicators. Network counters include other traffic from the guest.

```sh
# Linux test host
python3 -B tests/live_web_transfer.py --live-tor out/bin/live "$HOSTNAME_FILE"
python3 -B tests/live_global_web.py --live-tor out/bin/live --with-peer

# Disposable live guest
cd /tmp
python3 -B web_journey.py --disposable
python3 -B web_journey.py --disposable --skip-images
python3 -B web_journey.py --disposable --public
python3 -B web_launch.py --disposable --quick --meter --global-scale --two-sites --repeat-onion
python3 -B web_launch.py --disposable --quick --meter --compare-images --reverse
python3 -B web_vm.py --disposable --controls
```
