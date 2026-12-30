# MeshTor OS 0.5.0 desktop and test guide

[Download MeshTor OS 0.5.0](https://github.com/gary23w/meshtor/releases/tag/v0.5.0) for x86-64 PCs. The image is unsigned. MeshTor Web uses Python GI and Debian’s WebKitGTK 4.1 runtime. For release measurements and limitations see the [final two-VM test report](web-privacy-preview.md). This guide also records development runs with earlier images.

## Try the layout without booting

Run `python3 tools/wireframe.py` from the project root. Open `out/meshtor-wireframe.html` in a browser. This file contains the actual landing-page markup, CSS, fonts, illustration, controls and catalogue with a sample state provider. It has no network access. Use sample data only. It simulates a few editing and navigation actions. It cannot create a real network, verify an invitation, open an onion site or store keys.

1. Use the top preview controls to switch between Global, Private only and Offline LAN. Switch the appearance between 0rcus and Standard.
2. Press `/`, type part of a site name, then open the result to see its full address. Clear the field, select a category or expand the full list.
3. Choose **Orchard** in **My Internets**. Open **Garden** or type `garden.mesh` into the local address field. Go back to the front page. Web access is initially off for this Internet.
4. Return to Global and open **Create Internet**. Try a private front page or inspect the settings. Reload the preview to reset the sample data.

![Standard theme with the private-only start page in MeshTor Web](preview-standard.png)

The desktop uses the number keys 1 through 6 to open the six visible apps. Tab, arrow keys, Return and Space work on the launcher. The illustration on the landing page is a static drawing. It does not plot peers, geography, IP addresses or traffic. The short entrance effect honors reduced motion. The desktop background is a small bitmap calculated at startup with no animation service.

## Browser and display checks

The launcher repaints its existing canvas when the theme changes. The session reloads Openbox and signals its own tint2 panel. The launcher, Tor client, chat links and browser stay open. For WSLg use [the Linux pair launcher](../tools/live_pair.py) to keep GTK and the mirrored Windows frames the same size.

On two diskless, network-disabled x86-64 QEMU/KVM guests with two CPUs and 2 GiB each, we measured the increase in the desktop user's summed proportional set size after opening the same local Global page. At 12 seconds the Firefox preview added 497,280 KiB and the WebKitGTK preview added 271,883 KiB. At 17 seconds the increases were 492,873 KiB and 267,827 KiB. This is one comparison of the local start page. External sites, additional windows, graphics drivers and active Tor circuits can change memory use. The first WebKit build used for the measurement preceded the same-document navigation correction.

### Earlier WebKit development build

This earlier development build preceded the release’s website isolation and script controls. It contained the regular Global boot configuration. The host provided each VM a separate user-mode network. We used the guest desktops with no guest test service, shared storage, injected peers or invitation.

- Two fresh VMs displayed Tor readiness at 21.0 and 22.6 seconds from QEMU launch. The first confirmed direct connection in the second guest was at 81.6 seconds. We matched the complete session address in each **My identity** dialog against the peer selected on the other VM. No addresses or messages are included in this report.
- We alternated 0rcus and Standard ten times per guest, then four more per guest with MeshTor Web open. For each of those 28 changes we checked the Tor and peer indicators in the newly painted palette. Host-side QEMU snapshots first showed the change 107–116 ms after simulated mouse-down, including a 100 ms press and sampling interval. This measures the guest display. It does not measure Windows presentation time or the slower wallpaper, panel and browser refresh. We also clicked the theme button in the mirrored Windows display and changed back and forth from the site's settings.
- The Tor Project onion service loaded from the bundled library. On the preceding browser build we also observed `IsTor: true` from the Tor Project's HTTPS checker and saw the browser refuse the same request after creating a private Internet with web access off.
- Earlier, the Windows mirror had stopped updating while guest input still worked. Setting the geometry on the X11 side restored both windows. During a subsequent run with a heavy web page and less than 1 GiB of free host RAM, switches were delayed and both QEMU processes eventually exited. Their logs did not identify the reason. We cleared temporary build trees and tested the new pair above. These checks cannot exclude other host or guest stalls.

To repeat, open **Chat** on both desktops, select the peer and compare both full addresses under **My identity**. Leave both chats open and select the launcher in each panel. Cycle **Use Standard** and **Use 0rcus**, checking the pointer, peer count and clock. Repeat with **Internets** running. Verify the local page, browser toolbar and launcher agree after the next refresh. Do not resize an exported WSLg window from a Windows automation tool.

## Earlier live Tor results

Three QEMU/KVM guests ran simultaneously on one computer. Each received two virtual CPUs, 2 GiB of RAM, a fresh live session, a separate embedded Tor client and its own user-mode network. A test-only service override set a new random discovery label per trial, changing the rendezvous addresses and mesh key. The protocol and automatic discovery code paths were the Global ones. No production Global chat, invitations, preloaded peer contacts, LAN discovery or hosted directory were used. The public population and a large geographically distributed deployment remain untested.

Times below are elapsed host wall-clock seconds starting when the harness launched the first VM. The finish requires all three guests to report two direct peers each and receive an application message from each of the other two. The harness then requires 15 seconds of stable counts. Times exclude that final hold. A Tor connection alone is insufficient.

| Guest starts | 0.4.0 baseline | 0.5.0 preview |
| --- | --- | --- |
| Together, first run | 68.7 s | 40.2 s |
| Together, second run | 62.4 s | 35.2 s |
| Third guest at 45 seconds, first run | 73.2 s | 68.0 s |
| Third guest at 45 seconds, second run | 133.9 s | 83.0 s |

In the simultaneous starts, the average fell from 65.55 to 37.7 seconds, about 42%. The late guest needed about 23 and 38 seconds from its own launch on the preview. These four trials per version do not establish a general latency guarantee. The host also performed build or installation work during some runs. Tor directory state, publication time, routes and host load vary. Page throughput and site loading speed were not measured here.

During the second simultaneous preview trial the harness stopped guest 3 at 50.2 seconds. Both survivors reported the departure by 122.1 seconds. A fresh guest booted after that and the full group exchanged messages again by 153.5 seconds. Detection of a hard disconnect took about 72 seconds. A replacement joined in about 31 seconds after the harness started it. A dead link can stay visible until an I/O failure or the receive timeout.

Early development builds had three distinct problems. One group showed two neighbors on each machine but missed a first message. One staggered group still had an isolated peer at 190 seconds. A separate Global chat test exceeded its 220-second discovery window. The final code picks one connection before acknowledging crossed dials, sends prompt authenticated contact updates, retries sparse slots independently and lets an isolated volunteer switch once to the other slot on failure. All four final trials and the separate chat test passed. Public introductions remain untrusted. A participant can supply bad hints or crowd out other volunteers. No check here demonstrates anonymity.

### Other checks

- The release Rust suite passed 366 tests, including a regression test using two real Noise handshakes scheduled in opposite orders. The Python suite passed 29 tests. The offline wireframe loaded without external requests at 320, 360, 800 and 1280 pixels wide.
- In a separate live Tor run, Global and private direct messages, group delivery and stale-recipient rejection passed by 73 seconds. The remaining private members transferred 32,000 bytes after the original host left by 75 seconds.
- The two-node Internet test received the signed listing at 63 seconds. Password rejection, signature validation, private DNS, device updates, name removal and gateway closure on service loss passed by 82 seconds.
- The library was checked through the MeshTor SOCKS gateway with remote name handling. All 19 retained sites reached HTTP 200, including redirects and a Guardian retry. A duplicate manual redirected to Tor Support and was removed. The offline unit test verifies the version and [onion address checksum](https://spec.torproject.org/rend-spec/encoding-onion-addresses.html). That check cannot determine who runs a site. The [catalogue](../rootfs/usr/local/lib/meshtor/browser/sites.json) lists the publisher references.
- QEMU Firefox opened the Tor Project onion site through the library. The theme switch was checked both ways. Offline boot hid the library. A private Internet started with external web access off.
- The finished ISO also booted from an emulated read-only USB mass-storage device with no attached disk or network adapter. The 0rcus launcher and Firefox started. The library could be read locally and **Open via Tor** stayed disabled.
- With the network disconnected, the preview installed to an empty 16 GiB virtual disk in Offline LAN mode. The VM booted without the ISO, unlocked the encrypted root and accepted the separate user login under UEFI and legacy BIOS. The Standard theme chosen under UEFI survived a full shutdown and BIOS boot. The installer erases the selected disk, needs at least 12 GiB and leaves boot files readable. No physical hardware, ARM board, phone or Secure Boot configuration was qualified.

## Reproducing the checks

Use a clean Linux build directory and the [normal build instructions](../README.md#build-the-iso). The preview does not need Chromium, Playwright or QEMU installed in the guest. For the optional UI test, make `playwright-core` available to Node on the development machine and point `CHROME` to your installed Chrome or Chromium executable.

```sh
python3 -B -m unittest discover -s tests
python3 tools/wireframe.py
node tests/preview.cjs
python3 -B tests/live_internets.py --offline out/bin/live
python3 -B tests/live_social.py --live-tor out/bin/live
python3 -B tests/live_internets.py --live-tor out/bin/live
```

For the VM test, use a separate disposable checkout for the **instrumented** ISO. After `configure.sh` finishes in the inner PREPARE block of `assemble.sh`, source `. "$src/tests/vm_overlay.sh"` immediately before the closing PREPARE delimiter. Keep the test ISO separate and never distribute it. The probe requires a randomly named lab and refuses to start without one. It binds the test transport to different loopback ports. Its purpose is peer discovery and messaging. The normal browser gateway should be checked on a clean build.

Use an empty private directory on a tmpfs with enough space for the kernel and initrd. Extract `/live/vmlinuz` and `/live/initrd.img` from that test ISO into this directory. Set `PROJECT` and `LAB_ISO` to absolute paths. Run each command from a fresh directory as a normal user with KVM access.

```sh
python3 "$PROJECT/tests/vm_mesh.py" "$LAB_ISO" --timeout 190
python3 "$PROJECT/tests/vm_mesh.py" "$LAB_ISO" --late 45 --timeout 190
python3 "$PROJECT/tests/vm_mesh.py" "$LAB_ISO" --replace --timeout 320
```

The probe prints counts and times. Keep the serial output and QMP sockets private and discard the temporary directory after the trial. The preview intended for installation was assembled separately with no test units or probe. Its transport binary matched the instrumented final build byte for byte.
