# Onion navigation in MeshTor Web

## What can get faster with peers?

Global introduces peers. Its [web gateway](../src/gateway.rs) opens an isolated Tor route for a tab's site. The gateway takes the origin and connection policy from [the browser](../rootfs/usr/local/lib/meshtor/destinations.py). The browser can use it with zero neighbors. Adding neighbors does not pool their bandwidth for a live website.

User-created Tor Internets support a different operation. When a member requests a signed collection, [the scheduler](../rootfs/usr/local/lib/meshtor/library.py) can divide missing blocks among up to three willing providers. Small requests use one. A provider learns about requests it serves. The reader verifies each block against the owner's signed index. See the [prior peer transfer tests](atlas-preview.md#peer-transfers). The browser timings below measure the first path only.

## Keeping a pending connection

Pressing Enter again while the gateway was setting up an onion stream closed that stream's owner and started over. The local change keeps the pending work in the same tab, on the same Internet, with the same scheme, exact hostname and settings. If the user submits a different path on that same origin before the gateway is ready, only the latest submitted path reaches WebKit. Merely editing the address does nothing. Stop and network changes clear the destination. Explicit resets, redirects and managed tabs remain separate. This adds no peer requests, prefetching or automatic form retries.

## Live Tor observations

[Numeric samples](onion-navigation.csv) include every attempt. Each run used two fresh diskless QEMU/KVM guests in opposite visit orders with separate Tor clients, two vCPUs and 1,792 MiB of RAM per guest. The base was MeshTor OS 0.6.2 amd64 (`05e94fa28093bbf921e6fc3c2242358045320321b53b00150549c8e37bf72018`). Temporary guest overlays ran the benchmark. The fix runs replaced only the stock browser module with the pending navigation change. They exclude other work in progress in the source tree.

- **stock** and **fix** use a single address submission.
- **stock-repeat** and **fix-repeat** press Enter again at roughly 1.25 and 2.5 seconds on the three fixed onion library addresses, only while the exact address is still pending. The replacement count tracks whether the browser discarded its pending route on those extra presses.
- **prototype** tried starting WebKit navigation earlier while withholding permission until the stream was ready. This separate experiment still had a connection timeout. It was discarded.

All ten guests passed the separate live Tor egress check. No peer count was controlled or recorded.

**onion** covers the Tor Project, Debian and the DuckDuckGo Lite form. **https** covers the Debian and Tor Project public pages. **search** is a separate, single DuckDuckGo Lite onion query for `debian`. A search requires a visible result linking to Debian. A form requires a visible, enabled search field. Other pages require the expected resource marker. The text probe looks for 40 characters laid out in the viewport. It estimates readability and does not measure physical screen paint.

Times in seconds are medians for validated visits. Release measures submission to browser navigation. It includes waiting for the confirmed stream on onion sites. Public HTTPS can start WebKit earlier, so that column does not measure a completed HTTPS connection. The end column measures the benchmark's wait for loading and any search check. RX and TX are total decimal MB across **all** attempts in each row, including failures, Tor, discovery and other guest traffic. Differing completion rates make byte totals unsuitable for estimating savings.

| Group | Run | Valid | Replaced / repeats | Release | Readable | End | RX | TX |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onion | stock | 6/6 | — | 4.61 | 6.01 | 16.73 | 7.89 | 1.11 |
| onion | prototype | 5/6 | — | 3.85 | 4.82 | 5.66 | 5.79 | 1.70 |
| onion | stock-repeat | 4/6 | 12/12 | 9.48 | 10.64 | 13.58 | 5.39 | 2.16 |
| onion | fix-repeat | 6/6 | 0/11 | 3.84 | 6.74 | 9.30 | 7.98 | 1.67 |
| onion | fix | 5/6 | — | 6.12 | 6.71 | 12.29 | 8.39 | 2.48 |
| https | stock | 4/4 | — | 0.01 | 1.78 | 7.21 | 7.57 | 1.14 |
| https | prototype | 4/4 | — | 0.02 | 1.59 | 7.61 | 7.63 | 1.23 |
| https | stock-repeat | 4/4 | — | 0.01 | 1.57 | 5.18 | 7.58 | 1.14 |
| https | fix-repeat | 4/4 | — | 0.02 | 1.63 | 6.66 | 7.45 | 0.86 |
| https | fix | 4/4 | — | 0.01 | 0.88 | 5.46 | 7.58 | 0.91 |
| search | stock | 2/2 | — | 2.29 | 3.76 | 4.27 | 0.13 | 0.04 |
| search | prototype | 2/2 | — | 6.36 | 7.65 | 8.28 | 0.31 | 0.17 |
| search | stock-repeat | 2/2 | — | 2.70 | 3.81 | 4.15 | 0.19 | 0.15 |
| search | fix-repeat | 2/2 | — | 2.88 | 4.66 | 7.30 | 0.15 | 0.06 |
| search | fix | 2/2 | — | 7.97 | 9.57 | 10.09 | 0.48 | 0.20 |

## Interpretation

In the repeated-entry test the stock browser replaced all 12 pending attempts. The fix kept the original attempt on all 11 extra presses. One route was ready before the second press. Two stock library loads failed before reaching a document, one at the 52-second test limit and one at 6.83 seconds. The first guest had already returned to the portal before the final Home check, so its quick-start handoff precondition also failed. Both patched guests completed all three repeated library visits, their two public pages, the search, the Tor check and the handoff.

A normal single submission can still be slow. On stock the Tor Project onion showed text at 4.45 and 43.45 seconds. On the latter visit the browser waited 43.11 seconds to start navigation. With the fix the slowest Tor Project visit spent 44.82 of 45.42 seconds waiting for the gateway. Debian in the second fix guest was readable at 12.96 seconds and still loading at the 52-second test limit. It is recorded as incomplete. All ten direct DuckDuckGo Lite searches showed the expected result. The prototype failed on the second guest's Debian onion visit after 45.03 seconds.

The runs used different, uncontrolled live routes. They establish the change in restart behavior. The small samples cannot establish a general speedup, bandwidth reduction or effect of increasing the Global peer count.

## Repeating the measurements

Use [the disposable guest probe](../tests/web_launch.py) with [its WebKit helpers](../tests/web_vm.py) in an uninstalled live test environment. Keep both together on the probe import path. Use the same probe for both browser versions. Run as the desktop user from a fresh session each time. Add `--reverse` to the second guest of each pair.

```sh
python3 -B tests/web_launch.py --disposable --quick --meter
python3 -B tests/web_launch.py --disposable --quick --meter --repeat-onion
```

The probe makes real network requests. Never use someone's browsing session. The initial baseline and prototype used the equivalent temporary release timer. The repeated and final runs used the local probe changes. The two tested modules have SHA-256 values of `d96ac08717115f3c0abeff1395c34246c3aab974ba540871954bb87da3934996` (stock at `0845fe2`) and `cc1de357136dec1bcd0b5a9261dde2a51b0a5123f298e620195709410b89ff83` (stock with just this fix).

In the CSV, `tor` is the Tor egress check, `torweb` and `debian` are public HTTPS, and `onion`, `debonion`, `duck` and `search` are the onion visits in the order described above. A negative time means the event was never observed or was inapplicable. When readability was unobserved, its byte counters are zero. The guard field checks the presence of a sandboxed ephemeral view and expected image and script settings. A missing view scores zero. The probe keeps counts and timings only.
