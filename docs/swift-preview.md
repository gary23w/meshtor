# MeshTor OS 0.6.0 Swift

Swift is a local, unsigned amd64 preview based on [Coast](coast-preview.md). A running live session keeps the version it booted. Save your work before changing images. To try Swift without changing a disk, select **Start MeshTor OS live**. The installer erases the selected disk and does not upgrade an existing installation.

## Search on an onion service

- Open **Web** or press **Super+B**. Type a phrase, press Enter and choose **Search DuckDuckGo** to submit it. Type a site address instead to navigate directly. An invalid address never becomes an automatic search.
- To search from the site's own form, open a new tab and choose **DuckDuckGo**. The same shortcut is in the onion library. The [DuckDuckGo Lite form](https://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion/lite/) also works as a bookmark in Coast.
- DuckDuckGo offers [two search pages that work without JavaScript](https://duckduckgo.com/duckduckgo-help-pages/features/non-javascript). Swift uses the Lite page on the same v3 onion service. It has a simpler layout and fewer features. In the live tests the previous page could finish loading without displaying a usable result.
- MeshTor upgrades the old onion homepage and its single-query search links when opening them. Other domains, subdomains, paths and multi-parameter links stay unchanged. Search terms are visible to the search provider and may appear in the address bar. No keystrokes go to a suggestion service. There is no automatic fallback to a public search domain or another provider.
- Use **F10** for page options. Turning off images can save data. **Text only** disables form submission. Leave it off to use the search form. Click **Try again** after a failed connection to request another attempt.

## Desktop

Open **Home → Shortcuts** or **Settings → Keyboard shortcuts**. The guide groups the active key bindings by desktop, windows and workspaces, launcher and browser. Home keeps the clickable launchers and workspace buttons. The keys still work when their guide is closed.

An X11 session keeps covered windows backed by server-side pixmaps when Composite is available. The supervisor holds one X connection across theme changes. The [isolated repaint test](../tests/drag_x11.py) moves a covering window while the app underneath cannot process repaint events. It requires Xvfb and xauth on the test host. Run `python3 -B tests/drag_x11.py`. On this host 82 of 82 exposed samples were incorrect without backing and none with backing. On a clean ISO in a 1280×800 QEMU guest, a 28-step terminal drag also left no changed pixels in the sampled exposed area at the end of the drag or 100 ms later compared with the settled frame. This is a synthetic stress case. A normal terminal drag in the previous QEMU guest didn't leave a persistent mark in a settled frame.

## Agent Garrett

- **Local mode** launches the packaged desktop with `--local`. Use **Settings → Models** to select your own trusted model server. There is no language model bundled on the ISO. A provider you choose can see the requests you send. Local mode changes the model destination. It does not disable networking for tools or guarantee that all data stays on the computer. To return to hosted chat, turn off local mode in Settings.
- **Open Garrett** opens the existing profile. Choose **Sign in with Agent Garrett** in the desktop app and use email in its dedicated account window. Wait for your code and enter it there. Review the permissions before granting access. Creating an account separately does not connect the app.
- If the page stays blank, **Simple view** starts the original request in a fresh session with local styling. This removes remote Garrett stylesheets from the loading path. The hosted form, verification scripts and permissions still belong to the provider. **Restart sign-in** also clears the current form and starts again from the original link. Neither option resends a form. If the request has expired, close the window and initiate a new sign-in from the app.
- Cloudflare is an optional provider. A verification rejection can still occur. [Cloudflare documents limited support for embedded browsers](https://developers.cloudflare.com/cloudflare-challenges/reference/supported-browsers/). A visible login form does not prove that the provider will accept a session. A local model does not require that authorization.
- The Garrett silhouette has a transparent surround in the launcher, panel and account window. A light contour keeps the black mark visible on both palettes.

## Connection handling

A browser site session has its own temporary WebKit context and Tor isolation group. Onion services and account windows wait for a confirmed stream. On a normal site's own public HTTPS connection the TLS handshake can overlap stream setup. Once a stream has been handed over, MeshTor cannot retry it automatically.

A timeout, a collapsed circuit or a temporary remote DNS error before first handoff can trigger one sequential retry within the same 45-second budget. The initial connection to an onion service can also retry a failed rendezvous once within that budget. Later connections to the exact same onion host and port share a single additional retry across the entire session. The gateway cannot replay HTTP requests or form data. It does not retry authorization failures or relax certificate checks. Switching Internets or closing the site revokes the old route. An explicit retry of a failed first navigation starts a fresh site session, even if WebKit kept a stale address. When retrying that public HTTPS address, MeshTor waits for the Tor exit to confirm the destination connection before allowing TLS to start. The retry keeps the tab's existing resource permissions.

Normal tabs retain their image, script and third-party HTTPS defaults. Scripts and external sites can still track visitors. The Tor checks below cover the tested browsing sessions. They do not establish anonymity or parity with Tor Browser. Web requests do not use other MeshTor users as exits.

## Live Tor results

All four Swift VMs displayed a usable DuckDuckGo form and a result link. None of the four Coast VMs displayed a result link. Across all sites 22 of 24 Swift visits passed the full-load check, up from 18. Both unfinished visits were to the Debian onion mirror. Text appeared after 10.53 and 6.94 seconds. WebKit still had six and seven resources open respectively at 52 seconds. This was a test cutoff. A real tab can continue loading.

These runs used no manual retries. The final adjustment to manual retry is covered separately below.

The intermediate build tried waiting for Tor to confirm every connection, including public HTTPS, before starting TLS. HTTPS text took 1.97 seconds at the median. Swift restored overlapping setup for the site's own public HTTPS and allowed a second attempt on an initial onion rendezvous failure. HTTPS still took about 0.19 seconds longer to show text than Coast, even though its median full load was faster. The all-site median to readable content was also higher, and now includes four search results that never appeared on Coast. The largest traffic saving was on DuckDuckGo. The results do not establish that most sites use less bandwidth.

Times and traffic to readable content are medians. The last column is the sum of both directions, including unsuccessful attempts. The onion breakdowns overlap. MB and kB are decimal.

| Visits | Build | Readable | Fully loaded | To readable | To full load | Traffic to readable | Total RX + TX |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All sites | Coast | 20/24 | 18/24 | 3.44 s | 6.87 s | 50.9 kB | 36.954 MB |
| All sites | Intermediate | 22/24 | 21/24 | 2.96 s | 5.51 s | 62.1 kB | 28.363 MB |
| All sites | Swift | 24/24 | 22/24 | 3.67 s | 5.15 s | 56.7 kB | 31.259 MB |
| Public HTTPS | Coast | 8/8 | 8/8 | 1.17 s | 5.81 s | 24.2 kB | 15.692 MB |
| Public HTTPS | Intermediate | 8/8 | 8/8 | 1.97 s | 7.10 s | 26.7 kB | 15.769 MB |
| Public HTTPS | Swift | 8/8 | 8/8 | 1.36 s | 5.33 s | 25.2 kB | 15.579 MB |
| All onion | Coast | 12/16 | 10/16 | 5.89 s | 10.82 s | 66.2 kB | 21.262 MB |
| All onion | Intermediate | 14/16 | 13/16 | 3.50 s | 4.36 s | 74.3 kB | 12.594 MB |
| All onion | Swift | 16/16 | 14/16 | 4.00 s | 4.81 s | 70.2 kB | 15.680 MB |
| Debian and Tor onion | Coast | 8/8 | 7/8 | 8.03 s | 24.90 s | 56.0 kB | 16.038 MB |
| Debian and Tor onion | Intermediate | 7/8 | 6/8 | 3.93 s | 8.92 s | 64.9 kB | 11.969 MB |
| Debian and Tor onion | Swift | 8/8 | 6/8 | 4.27 s | 9.22 s | 56.7 kB | 15.034 MB |
| DuckDuckGo form and results | Coast | 4/8 | 3/8 | 5.23 s | 5.39 s | 141.5 kB | 5.225 MB |
| DuckDuckGo form and results | Intermediate | 7/8 | 7/8 | 3.41 s | 3.70 s | 75.1 kB | 0.625 MB |
| DuckDuckGo form and results | Swift | 8/8 | 8/8 | 3.98 s | 4.55 s | 75.9 kB | 0.645 MB |
| DuckDuckGo results only | Coast | 0/4 | 0/4 | — | — | — | 3.763 MB |
| DuckDuckGo results only | Intermediate | 3/4 | 3/4 | 3.57 s | 4.12 s | 78.4 kB | 0.317 MB |
| DuckDuckGo results only | Swift | 4/4 | 4/4 | 4.05 s | 4.58 s | 78.4 kB | 0.338 MB |

### What was measured

Each of the three builds ran on two fresh VM pairs. That gave four guest boots per build, each with two virtual CPUs and 1,664 MiB of RAM. All 12 Tor checks passed. Each diskless QEMU/KVM guest had its own Tor client and joined one other guest over live Tor using disposable private network credentials. Each measurement ended with one connected peer. The original preview guest was excluded.

Each guest used the normal MeshTor Web quick-launch settings with images, JavaScript and third-party HTTPS enabled. One guest opened Debian HTTPS, Tor Project onion, an explicit DuckDuckGo search, the Tor check, the DuckDuckGo form, Tor Project HTTPS and Debian onion. The other ran in reverse. Switching sites created a new site session. We did not pin circuits or exits.

The [guest probe](../tests/web_launch.py) measured address activation to 40 characters of laid-out text in the viewport. For DuckDuckGo it required a visible input or a visible, nonempty link matching the expected result for a fixed public test query. It sampled in an isolated test world at commit and about every 95 ms for up to 35 seconds after commit. These checks estimate when a user can read or search the page. They do not measure the first painted pixel. Completion required a finished WebKit load and a content check. The cutoff was 52 seconds per visit. An early failure could end the sample sooner. A blank search page that reported 100% still failed.

The [individual measurements](swift-web.csv) include non-loopback interface counters from each guest. RX plus TX covers both directions, Tor and background mesh traffic while each visit was timed, including failed visits. Traffic outside these windows and the separate Tor checks are excluded from the page totals. Counters are not exact HTTP payload sizes. No packet capture, page content, query logs, exit addresses, persistent profiles or peer identities were collected for the report. Empty readiness fields indicate a missing milestone. The median for each milestone uses only visits that reached it.

The measurements include different circuits and changing site conditions. In particular, one baseline guest saw several slow onion connections. The sample cannot isolate a gateway effect or establish a general speedup across Tor. Peer count stayed constant.

Run `python3 -B tests/swift_report.py` to check the paired records and reproduce the summary. The disposable [guest runner](../tests/peer_web_vm.py) uses the Meter profile for page measurements, Form for in-page searches, Images for the separate image comparison and Guard for privacy checks. Never distribute a test image. The clean ISO omits the test keys, probes and test serial access.

### Further checks

In an additional pair of guests, submitting a search on an already open Lite page over Tor produced a visible matching result in 1.65 and 1.63 seconds. Full loads took 2.17 and 2.09 seconds. These warm searches used the intermediate browser and are excluded from the table.

The separate [recovery test](../tests/web_vm.py) deliberately gives WebKit an unreachable local proxy and then requests Reload. With early TLS on manual retries, two of four attempts loaded the Tor check. One separate redirect also failed. The final build waits for confirmation on those retries. The revised test leaves the old proxy broken and verifies that the browser releases the old connection. Three of four guests reached that step. All three recovered through a new route in 0.91–1.68 seconds. The fourth failed its initial Tor check and exited before the forced failure. Do not interpret these results as a guarantee that a Tor circuit or remote service will respond.

The three guests that reached the isolation checks kept temporary, sandboxed sessions, denied both disallowed destinations and closed the old stream on an Internet switch.

Two fresh Swift test guests reached the Agent Garrett email form over Tor, one using the regular view and one using Simple view. Both reached Cloudflare's login form. Coast also reached the forms in both control guests, so this test could not reproduce the persistent blank screen reliably. The bundled app authenticated a temporary local profile without a network adapter. The clean ISO also opened the Local mode dashboard with Cloudflare disconnected. The WebKit return path for each provider used a synthetic local response. One first attempt at the local fixture failed while other builds were running. Both passed on a fresh pair. No personal credentials, email codes or provider approvals were supplied. A real hosted sign-in, Cloudflare verification and token exchange remain unconfirmed.

### Image comparison on the Debian onion site

If a large page keeps loading, use **F10 → Show images** or **Ctrl+I** to turn pictures off for that tab. Turning pictures off starts a new load. Save unfinished forms first. This can reduce data use while keeping forms and JavaScript available.

A separate pair of Swift guests visited the same Debian mirror with images enabled and disabled, starting in opposite modes. Each visit used a fresh site session. Both Tor checks passed and both guests had one connected peer throughout. The follow-up allowed up to 100 seconds to observe late completions, with the same 45-second connection budget. These four visits are excluded from the main comparison.

| Guest and order | Show images | To readable | To full load | RX bytes | TX bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 first | On | — | Connection timed out at 45.03 s | 17,404 | 15,078 |
| 1 second | Off | 9.45 s | 12.83 s | 81,498 | 57,202 |
| 2 first | Off | 36.04 s | 43.73 s | 73,348 | 34,912 |
| 2 second | On | 13.32 s | 82.63 s | 2,487,576 | 192,774 |

The image-free visits used 108–139 kB each. The one completed full-image visit used 2.68 MB. On that visit the text was readable more than a minute before the page finished. Image settings cannot shorten a slow initial connection. The small sample and different network paths limit comparisons.
