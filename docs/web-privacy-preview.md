# MeshTor Web 0.5.0 privacy and performance

[Release ISO](https://github.com/gary23w/meshtor/releases/download/v0.5.0/meshtor-os-0.5.0-amd64.iso) · SHA-256 `71249c777c133821ed60f96e6384d86eb8d01f0f148ff6428f3d46c99a005295`

Tested on 29 December 2026 with two independent diskless QEMU/KVM guests per run. Each used 2 GiB of RAM, two virtual CPUs and its own Tor client. The automatically started private browsing checks ran inside the guests. The clean user image excludes the probe, test hooks and serial test access.

## Measurements

The [guest probe](../tests/web_vm.py) checked page content rather than treating a completed load or a proxy connection as success. Both guests returned a positive result from the [Tor Project check](https://check.torproject.org/) and received the Tor Project page over its bundled v3 onion address. The probe uses the live response in memory and emits only aggregate results. No IP, page content, invitation, account, peer identifier or browsing profile is part of this report.

| Measured in the guest | Previous browser 1 | Previous browser 2 | Updated browser 1 | Updated browser 2 |
| --- | ---: | ---: | ---: | ---: |
| First example.com HTTPS load | 2.224 s | 1.830 s | 2.014 s | 1.753 s |
| Same-page reload | 0.478 s | 0.657 s | 0.331 s | 0.503 s |
| Tor check response | 1.029 s | 1.141 s | 1.231 s | 1.600 s |
| Tor Project onion page complete | 10.462 s | 12.504 s | 11.152 s | 12.183 s |
| Browser proportional memory after first HTTPS load | 360 MiB | 333 MiB | 351 MiB | 329 MiB |
| 95th percentile GTK timer delay | 2 ms | 2 ms | 2 ms | 2 ms |
| Largest GTK timer delay | 490 ms | 541 ms | 237 ms | 234 ms |

The new onion loads reached WebKit's commit event in 6.414 and 5.105 seconds. That event marks the start of the new document. It does not measure the first visible pixel. Browser memory after returning home was 283 and 282 MiB. Proportional set size includes the Python GUI and its WebKit descendants, apportions shared memory and excludes other desktop processes. The timer checks how late GTK ran a 25 ms callback during the four page loads. It does not measure network or click-to-paint time.

The baseline used the previous WebKit launcher with its shared SOCKS route on the same gateway build. The final run used the updated launcher, scoped routes and adaptive status refresh on fresh boots. Both columns start with a fresh browser process. No Tor exit or route was pinned. The small sample and changing Tor paths make a universal speedup claim unwarranted. In an earlier development run one onion connection failed before commit and the old retry logic lost the address. A separate run with the fix completed both onion loads in 4.793 and 7.986 seconds. A forced connection refusal then verified recovery on both guests.

## Clean image desktop check

After excluding the test code we booted two further guests from the same verified ISO. Both returned a positive result from the Tor Project check and opened the Tor Project onion service in MeshTor Web. We activated **Allow scripts for this site** with a pointer on one guest. A change of site restored **Scripts off**. We compared both session addresses locally and confirmed that each guest had the other as its direct peer. Each switched from 0rcus to Standard and back while connected. The launcher changed color within 107–108 ms of simulated pointer input. The timing measures the launcher only. Other windows can take longer to redraw.

## Checks in both updated guests

- Restrict public HTTP and a second hostname on an isolated SOCKS listener. Refuse an old network generation and close an in-progress SOCKS stream when switching to an unlisted Internet with web access disabled.
- Verify that the engine uses an ephemeral context with the process sandbox enabled. A local script fixture stays inert by default. The website has no access to the Internets script bridge.
- Enable scripts for one site, check UTC offset, language, viewport buckets and disabled WebRTC, WebGL, audio, device, service worker and offscreen canvas interfaces. Check that a local storage marker does not survive a session reset.
- Return to scripts off after a site change. Follow a real HTTPS redirect between the Tor Project's apex and www hosts. Recover from a deliberately unavailable local proxy without losing the requested address.
- Run the fixtures only in disposable test guests. The probe creates an unlisted test Internet in the live session. It does not post chat messages or publish a directory listing.

## Private Internet and gateway tests

The local suite passed 368 Rust tests and 38 Python tests. The two-node offline test completed in 13 seconds, including a check that the gateway shut down access after the page service exited. A separate two-node lab on live Tor detected a signed listing and closed the old web session on a network switch, but its first run timed out after waiting 220 seconds for the signed page. The cause of that timeout was not established.

On a fresh retry with readiness and peer counts, the listing arrived at 62 seconds. The visitor had verified the signed page and private DNS by 108 seconds. The landing-page update, departure, name removal and gateway revocation checks passed by 118 seconds. The fresh pair used the same binary and time limits. These were isolated lab nodes, separate from the two clean desktops used to check Global.

## Repeating the checks

On a fresh disposable live desktop, open a terminal as the ordinary user and run `python3 -I -B /path/to/web_vm.py --disposable` with a local copy of the test file. The probe opens several public sites, tests a new private Internet and leaves that disposable session on the private Internet. It refuses installed systems. Test instrumentation stays outside the exported ISO. In a successful run the final `done` line reports zero failed checks. A Tor outage or a changed test site can also cause a test to fail.

For local source tests use `python3 -B -m unittest discover -s tests`. The Linux build runs the locked release tests for the Tor-enabled Rust programs. With a freshly built `out/bin/live`, run `python3 -B tests/live_internets.py --offline out/bin/live` or `python3 -B tests/live_internets.py --live-tor out/bin/live` to check the private page and gateway transitions on a disposable lab network.

These checks do not establish anonymity, uniqueness within a population or equivalence to Tor Browser. No public fingerprint collection service was used. WebKitGTK, its network stack and its exposed APIs can still distinguish a device, especially when scripts are enabled. See the [Tor Project's fingerprinting overview](https://support.torproject.org/tor-browser/features/fingerprinting-protections/) and [guidance on other browsers](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/).
