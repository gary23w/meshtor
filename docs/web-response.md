# Measuring Web response

In a Web tab, press **F6** or select the connection badge. Timings are cumulative from the start of the visit. They clear when the site closes. The panel shows no address or browsing history.

| Marker | What it measures |
| --- | --- |
| Route requested | Time spent waiting for local access after submitting an address while Tor was starting |
| Sent to WebKit | Elapsed time when the browser dispatches that visit to WebKit |
| First document | Time until WebKit commits the main document |
| Page finished | Time until WebKit reports the load complete |

Only applicable markers appear. A public HTTPS connection can still be opening after dispatch. A site may show text before the page finishes or run scripts after it finishes. These times do not measure the network round trip or the physical display.

## Reproducing a local comparison

Use the same disposable live filesystem and isolated X display for both builds. Start with a fresh home directory, only loopback in the network namespace, and no MeshTor services running. Keep the WebKit sandbox enabled. Run `python3 tests/web_responsiveness.py --disposable` once per build and repeat in reverse order.

The test starts the actual local page server with a simulated gateway acknowledgement. It records how quickly the native address bar resumes a submitted visit after the acknowledgement. A local callback stops the visit before route allocation. The test repeats on the start page, a new tab and a tab whose startup polling interval has elapsed.

The second phase uses a local 1,200-row document and eight bursts of ten address changes while scrolling. It counts address repaints, full toolbar updates and hidden directory requests. It also checks that editing cancels an unstarted visit, a draft survives page activity, revoking access closes the site, and local and site views use separate ephemeral contexts.

Keep external tests separate. In an authorised disposable live guest, `python3 tests/web_launch.py --disposable --quick` uses the real gateway. Record the selected mode, circuit state, memory allocation and failures alongside timings. Local wakeups and toolbar changes alone cannot establish a Tor network speedup.
