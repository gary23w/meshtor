# Release tests and measurements

[All guides](README.md) · [Download MeshTor OS](../README.md)

See [benchmarks](benchmarks.md) for recent graphics, input and peer-to-peer tests.

## What we tested

### Release 0.6.4 checks

- All 381 Rust tests and 254 Python tests passed. Browser interactions passed at 1280 × 800, 800 × 540, 360 × 740 and 320 × 568. The shader coverage check passed at all 17 offsets.
- We rebuilt the MeshTor binaries and updated the desktop on the verified 0.6.3 filesystem. The image kept the same 775 installed packages. The filesystem, kernel and initial RAM disk matched the build outputs. The boot catalog contained both BIOS and UEFI entries.
- The first candidate booted in BIOS and UEFI guests. In private mode under UEFI, the firewall, MeshTor and page services were active. The Tor check returned true with public discovery off. We opened an HTTPS page, copied and pasted its address, opened the Page menu with F10 and checked the private Chat screen.
- We installed the first candidate offline to a blank 13 GiB virtual disk, removed the ISO, unlocked the disk and signed in. The installed desktop reported 0.6.4 with its root filesystem on `/dev/mapper/meshroot`. The installed Chat, Rain and device settings files matched the first candidate’s sources.

The final image changes one desktop file, `devices_ui.py`. It keeps successful renderer readings if the user switches tabs before the check finishes and retries failed checks. Two tests cover those cases. The final ISO booted in a 1 GiB, four-vCPU guest with KVM and VirGL. MeshTor Web reported **TOR CONNECTED** on Global. We also booted the final ISO under UEFI in private mode and matched the Settings file to the release source. All three services were active. The external Tor check had not returned when this guest shut down.

The [Chat integration test](../tests/chat_tor_vm.py) ran on three disposable guests over live Tor using an isolated discovery group and a test-only limit on the two end guests' direct connections. It exercised the Chat preview with the release's Chat changes. The end guests could reach each other only through the middle guest for Global discovery. The final ISO omits the test hooks and connection limits.

- Replies from both end guests appeared under the same post on the middle guest.
- A listing appeared one connection farther only after the owner allowed it. The recipient joined and verified two signed page revisions.
- A private invitation could be cancelled. An incorrect passphrase failed and the correct one worked. The intended pair exchanged private messages. The third guest received neither the invitation nor the room code.

[Graphics results](benchmarks.md) · [Tor measurements](ordinary-first-live.md) · [Download and verification](release-0.6.4.md)

### Release 0.6.3 checks

[Download and release notes](release-0.6.3.md) · [Graphics and peer transfer results](benchmarks.md)

- **Automated checks** passed all 379 Rust and 220 Python tests. The browser interaction suite passed at 1280 × 800, 800 × 540, 360 × 740 and 320 × 568.
- **ISO contents** passed the boot file and filesystem comparison. We built this image from the checked 0.6.2 filesystem with rebuilt MeshTor binaries, updated desktop files and five additional Debian packages. We regenerated the image with BIOS and UEFI boot entries. The bundled Garrett 1.1.79 files matched the signed Linux package. The ISO itself is unsigned.
- **Live boot** worked in BIOS and UEFI QEMU/KVM guests. The UEFI guest reported version 0.6.3, an active firewall and Tor egress with zero direct peers. MeshTor Web loaded a full-width page, copied and pasted a URL and opened the Page menu with F10. The installed browser script and subscription manager matched the release sources.
- **Graphics** worked through VirGL on an RTX 5070 and through Mesa software rendering. Rain ran alongside the bundled Garrett, MeshTor Web and Terminal on a diskless 1 GiB guest.
- **Display settings** responded to 30 tab switches and 10 menu openings in a single release VM. The slowest tab change took 133 ms. Manual Revert restored the previous mode after a switch to 800 × 600. The timer restored the previous mode after a switch to 640 × 480. An earlier WSL freeze with multiple VMs did not recur during this sequence. Its cause remains unresolved.
- **Installation** succeeded on a blank 13 GiB virtual disk with private networks selected. After reboot without the ISO, the disk passphrase and separate user login opened the encrypted desktop. The installed system reported 0.6.3 and the browser and subscription files matched the final image. Physical hardware was not tested.

### Release 0.6.2 checks

All 138 Python tests passed. A fresh live VM launched Agent Garrett 1.1.79 directly from the image. Both the desktop process and the command-line launcher used the bundled version. Over Tor, the first click on the download page reported that Garrett was already up to date. The release check rejected the earlier 0.6.1 image and an invalid cached package. Testing did not include a new encrypted installation or physical hardware.

### Release 0.6.1 checks

A fresh live VM connected over Tor and upgraded Agent Garrett from 1.1.78 to 1.1.79 with one click. A launcher window that was already open picked up the new version. Both the running application and the command-line version check confirmed 1.1.79. The second upgrade button reported that Garrett was already up to date. Both sign-in entry points displayed the standard page. Testing stopped before credentials or codes were entered. A fresh encrypted installation and physical hardware remain untested for this release.

### Release 0.6.0 checks

The [Edge test report](edge-preview.md) covers the 0.6.0 ISO and the disposable guests used for live Tor trials. All 376 Rust tests and 115 Python tests passed. In the main six-guest run all 36 pages became readable and 31 finished loading. Five Debian onion visits remained incomplete. Some additional trials timed out or failed to find peers. In two guests the Garrett sign-in form rendered over Tor. We tested callbacks with local fixtures and left hosted account sign-in unverified. Physical devices and a fresh encrypted installation still need testing on this version.

### Release 0.5.0 checks

The local suite passed 368 Rust tests and 38 Python tests. Both clean 0.5.0 guests automatically connected to each other. A separate private-page test timed out after 220 seconds and passed on a fresh retry. The [two-VM test report](web-privacy-preview.md) covers live Tor checks, HTTPS and onion timings, memory, the scripts setting, storage reset, redirect behavior and route revocation. The test probes stay outside the user image.

### Release 0.4.0 checks

- The Linux release suite passed 364 Rust tests and 26 Python tests. Run `python3 -B -m unittest discover -s tests` with Python 3.11+ and the cryptography package (41 or newer). Checks include invalid signatures, stale responses, passphrases, expiry, local-origin checks, zone isolation and storage permissions.
- Two isolated nodes on live Tor discovered a signed, locked listing and joined with the correct passphrase. An incorrect passphrase failed. The visitor received the verified front page and a changed device reading. Leaving removed the private name. No listing appeared in public chat. This run took 93 seconds including a 30-second stagger between host and visitor. Repeat with `python3 -B tests/live_internets.py --live-tor out/bin/live`. Use `--offline` for the isolated loopback test.
- A second Internet test on Tor finished in 132 seconds. We held a SOCKS handshake open and checked that changing Internets closed it. Ending the local page service removed its private DNS answers and blocked public resolution.
- A separate live Tor run verified DNS over UDP and TCP, HTTPS through SOCKS5 and CONNECT, two-way chat, peer removal and automatic discovery by a third fresh process. Tests used randomly named discovery groups.
- In a three-node chat run, the private group connected by 116 seconds and passed its message checks. The Global group did not form every direct link within the following 220-second discovery window. Repeating the test from fresh identities succeeded. The private group formed by 69 seconds, Global messages passed by 99 seconds, and the two private peers remaining after the host left transferred 32,000 bytes by 101 seconds. These results describe Chat. Serving signed Internet pages still requires the owner. To repeat, run `python3 -B tests/live_social.py --live-tor out/bin/live`.
- The ISO booted in QEMU/KVM. Firefox opened the Global directory on a UEFI guest. Two offline guests with only a virtual cable assigned their own IPv4 addresses without a router. One created Greenhouse and published a sample temperature with `mesh-page`. Its visitor verified the signature and reopened Firefox on `air.mesh` after selecting it as the start page.
- In a private-only VM, the browser loaded a public HTTPS page through Tor. Reloading it after entering an unlisted Internet with public access off failed. The page loaded again after leaving. Firefox can show a generic secure connection error while web access is blocked. Never bypass security warnings.
- On a disposable virtual disk we installed with **Offline LAN**, removed the ISO, unlocked the disk and logged in. We saved an owner profile, custom welcome, theme and `pump.mesh`. After shutdown and another unlock and login, choosing that profile restored the same owner ID, theme, page and offline mode. Physical hardware and independent security review remain outstanding.

![A saved Orchard Internet restored after reboot with its sky theme and pump page](orchard.png)

### Preview 0.3.0 checks

These local checks used disposable virtual disks in QEMU/KVM. They cover the preview builds tested here. They do not certify privacy, hardware compatibility or resistance to physical tampering.

- The release suite passed 362 tests with Tor enabled. On Linux, run `python3 -B tests/test_install.py`, `python3 -B tests/test_networks.py` and `python3 -B tests/test_shelf.py` for 19 additional offline checks. These use mocks or temporary files and issue no partitioning commands.
- Canceling at the last confirmation left a blank disk image's SHA-256 unchanged. In a separate test, the default live session left a previously installed encrypted disk unmounted and its SHA-256 unchanged. The installed home file and saved network list were unavailable in the live session.
- We installed offline, removed the virtual DVD, rejected a wrong passphrase and required a separate login. We checked the LUKS2 mapping, inactive swap, screen lock and the installed desktop. The disk booted with both UEFI and legacy BIOS. A LUKS header inspection showed the configured AES-XTS mode and an Argon2id slot using 524,288 KiB.
- With private-only mode selected, we refreshed the Debian catalog through the local proxy, installed GNU Hello and saved a private network. After a full shutdown and another boot, the test file and settings were intact, Hello ran, global discovery stayed off, and the saved code opened a new host session. Forgetting the network removed its local record. This check did not measure how long another peer would take to reconnect.
- After stopping the gateway, the firewall remained active, the local HTTPS proxy refused connections, a direct request to a test address timed out and the resolver configuration still pointed at loopback. These checks do not rule out every possible network leak.

### Preview 0.2.0 checks

- The Linux release suite passed 362 tests. Run `python3 -B tests/test_shelf.py` for five additional offline tests covering transfers, audience checks, bad data, file limits and overwrite prevention.
- On live Tor, three test daemons in an isolated discovery network formed a separate three-member private group by 62 seconds. We verified group sends, direct messages, rejection of a stale destination and isolation from a second private group. Public delivery checks finished by 126 seconds. Two members exchanged a 32,000-byte frame after the original host left. A second run of the same test with fresh identities linked the private group by 113 seconds and finished public delivery checks by 171 seconds. Both runs passed. These times include a deliberate wait before starting the other two daemons. They do not predict a specific join time. Run `python3 tests/live_social.py --live-tor out/bin/live` on Linux to repeat this test with new credentials. No public chat messages are sent by the test.
- In two QEMU guests, we re-hosted and joined a private network, sent a room line and exchanged direct messages through the desktop. One machine hosted a package manifest. The other saved it through Files. An independent SHA-256 comparison matched the original.
- We set a temporary owner password at boot, confirmed the desktop remained `user`, authenticated with `su -`, updated APT and installed and ran GNU Hello. After stopping the MeshTor gateway, an update failed at the loopback proxy. We also launched the game library, Net, the multiplayer host command and the Tools panel. These are selected checks on a preview build. Physical hardware and every included game have not been tested.
- We booted the private-only entry, verified that terminal public chat was unavailable, resolved a public name through the gateway and created a private room through Chat.

### Earlier 0.1.0 desktop and network checks

- The Linux release suite passed 360 tests with Tor support enabled. A second build from the committed assembly scripts passed its image checksum check. Its package versions matched the preview and its ISO hash differed.
- The preview booted under QEMU/KVM with legacy BIOS and UEFI. We opened the Web, Chat, Games and Terminal launchers. Firefox rendered a public HTTPS page through the local gateway with zero connected chat peers. In a separate boot with no network adapter, the desktop reported offline, public DNS returned no address and the local game ran.
- In the guest, system DNS, SOCKS5 and HTTPS CONNECT succeeded. With `meshtor.service` deliberately stopped, TCP connections to local ports 9150, 8118 and 53 failed. Direct guest connections to a test address on ports 443 and 53 were blocked, firewall drop counts increased and name lookup failed. The service was restarted. These checks cover specific failure cases. They leave other network conditions and possible leaks untested.

We ran two isolated peer trials on one Linux host over live Tor. Each used a new test network label and separate state for each daemon. Times for the first pair are measured from the start of the trial. We started the second daemon about a minute into each run.

| Trial | First two peers | After one peer left |
| --- | --- | --- |
| 1 | Exchanged random chat lines both ways by 92 seconds | A fresh third peer linked by 129 seconds from the start of the trial. |
| 2 | Exchanged random chat lines both ways by 95 seconds | The replacement peer failed to link within 245 seconds of its readiness check. |

**Reconnection is not guaranteed.** These measurements predate the concurrent introduction lookups in 0.2.0. Both runs detected the departure. Only one found the replacement within the test window. The second run also passed DNS over UDP and TCP and HTTPS through both proxies. These trials cannot establish a typical join time or the size of the public mesh.

The **Boot diagnostics** menu entry writes local checks to the serial console. The optional `meshtor.qa` kernel argument with that entry enables a [network test](../rootfs/usr/local/lib/meshtor/test-boot) against `example.com` and temporarily stops and restarts the gateway. Normal startup runs neither diagnostic. For a separate live Tor peer test on the build host, use `python3 tests/live_peers.py --live-tor out/bin/live`. It needs Linux, available loopback ports, space in `/dev/shm` and Internet access. It uses a fresh discovery label, makes DNS and HTTPS requests to `example.com` and removes its test state on exit.

### Measured first page loads

[94 browser timings](../bench/timings.csv) from 14 successful live Tor test networks compare the private mesh engine before and after the changes. Each version had two direct, three relayed and two mixed test networks. One additional setup failed on a local connection before navigation and was replaced. These are Chrome visits to a controlled site reached through a MeshTor forward. They measure the engine independently of the ISO's public Firefox gateway.

| Page and path | Visits per version | 0.4.0 median | 0.5.0 median | Change in time |
| --- | ---: | ---: | ---: | ---: |
| First load, direct | 10 | 2,183.5 ms | 2,384.5 ms | +9.2% |
| First load, relay | 15 | 4,468 ms | 4,742 ms | +6.1% |
| Repeat, direct | 4 | 796.5 ms | 985.5 ms | +23.7% |
| Repeat, relay | 6 | 1,841.5 ms | 2,023.5 ms | +9.9% |
| Light page, relay | 6 | 4,202.5 ms | 4,020.5 ms | −4.3% |
| Relay with simultaneous 128 KiB transfer | 6 | 4,491.5 ms | 4,415 ms | −1.7% |

**The main first loads took longer in this sample.** The two mixed cases finished slightly faster. Positive changes in the table mean longer waits. Tor paths varied, several visits shared each network and the sample is small. These results cannot establish a general speed gain or attribute a difference to a particular code change.

Timing begins at navigation after the Tor and mesh connections are ready. The page fetches CSS, JavaScript, six images and a fresh update. The ready check waits for decoded images and a paint opportunity. The main gallery has 236,538 bytes of static data available and the light page has 59,964. Every completed visit received its expected fresh update. See the [network harness](../bench/live_pages.py) and [browser checks](../bench/pages.cjs).

To repeat one network of each kind, install Python 3.10+, Pillow, Node.js and Playwright with Chromium on the Linux build host. These opt-in tests open temporary onion services on live Tor. Give every run a new output name. Set `BENCH_CHROME` to select an installed Chrome executable.

```bash
binary=out/bin/meshtor
digest=$(sha256sum "$binary" | cut -d' ' -f1)
python3 bench/live_pages.py --live-tor "$binary" "$digest" bench/results/relay-1.json
python3 bench/live_pages.py --live-tor --direct "$binary" "$digest" bench/results/direct-1.json
python3 bench/live_pages.py --live-tor --scenario mixed --paths 2 "$binary" "$digest" bench/results/mixed-1.json
```
