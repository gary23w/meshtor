# Release tests and measurements

[All guides](README.md) · [Download MeshTor OS](../README.md)

See [benchmarks](benchmarks.md) for recent graphics, input and peer-to-peer tests.

## Live console check

For a direct kernel boot with VirtIO graphics, include `video=Virtual-1:1280x800M@120` in the live kernel arguments, as in [GRUB](../grub.cfg). The `M` asks Linux to generate a CVT timing. The desktop uses that same timing so the driver can switch between the console and X without briefly disabling the display. A saved display choice still takes precedence.

1. Boot the live image and check that the temporary password prompt starts on a clear screen. Enter the password twice and let the desktop open.
2. In the guest, press **Ctrl+Alt+F2**. Sign in as `user` with the temporary password. Run `seq 100`, then `clear`. Check the right and bottom edges for leftover boot options or Xorg text, especially after resizing a VM window.
3. Run `echo tty2`. Return to the desktop with **Alt+F1**, then switch back to tty2. The shell and its output should still be there. Run `sudo journalctl -b -t meshtor-desktop` to inspect desktop startup messages. The live journal disappears at shutdown.
4. On VirGL, repeat the switch at least ten times and visit tty3 with **Alt+F3**. Check the VM window itself after each switch. In tty2, `stty size` should show 50 rows by 160 columns with the default font. On the desktop, check `glxinfo -B` for VirGL and `xrandr --current` for 1280×800 at about 120 Hz.
5. Exit the shell and return to the desktop. Log out. Check that a clean sign-in prompt appears and that the temporary password opens the desktop again.

## What we tested

### Release 0.7.4 checks

We used the [0.7.4 release ISO](installation.md#verify-the-download) for the boot and short outage tests. The service in the image matches the binary used in the separate three-guest trial below. The signed Agent Garrett 1.1.80 package and the unsigned OS image have separate [verification steps](build.md#checking-garrett-before-release).

- **Boot and Web.** Two diskless guests booted the release ISO, one with BIOS and one with UEFI. Both reported `MeshTor OS 0.7.4` with MeshTor and nftables active. Web started with scripts off and showed the download restriction under **F10**. On BIOS, the last line of `seq 100` and the shell prompt stayed visible in the 160 × 50 text console.
- **Local checks.** All 432 Rust tests and 531 packaged Python tests passed. We also ran five offline Web interface suites, the native desktop and workshop checks, and the offline network isolation checks. In the WebKit tests, Web blocked HTML attachments, binary files and PDFs. A direct WebKit download stopped before it received data or chose a destination. These tests cover specific behaviors and cannot rule out browser vulnerabilities.
- **Live Tor.** In a separate three-client run with the release service and an isolated Global label, all pairs connected 33.95 seconds after the last startup. After simulated route loss on two clients, one reached a peer in 13.72 seconds and the other in 13.96 seconds. All links and cover indicators returned by 42.45 seconds. A later single restart took 15.61 seconds to a neighbor and 18.02 seconds to all links. A separate Web test with a connected peer completed a delayed HTTPS exchange, verified a signed page and closed the browser lease when we revoked permission.
- **Compatibility.** We ran the 0.7.3 and 0.7.4 services with their matching Files modules in both directions. Chat, Standard and TFC transfers and a retry after a missing block passed. We also checked outgoing cover, mutual consent for faster cover, Mail and offline handoff. The graphics settings are unchanged. The [earlier VirGL tests](#release-073-checks) used the 0.7.3 image.

#### Short outages on the release ISO

We booted two diskless guests from the 0.7.4 ISO on one computer and checked 28 runtime files in each. They used live Tor, separate virtual adapters, one shared uplink and a single invitation. The private room host used Standard. The other guest enabled outgoing TFC. Both guests had a direct Global link before the first interruption.

Each row measures the time from restoring the receiver’s adapter. The private link and Global can return in either order.

| Transfer | Adapter off | Global neighbor | Private peer | File verified |
| --- | ---: | ---: | ---: | ---: |
| 4 MiB from Standard to TFC | 29.25 s | 19.77 s | 12.75 s | 27.09 s |
| 144 KiB from TFC to Standard | 26.28 s | 11.16 s | 37.25 s | 55.94 s |

Both guests lost their default route during their respective outages. Each restarted service kept the same room identity and timing mode. The returning guest sent its first chat line 109 ms after seeing the peer in the first test and 55 ms after seeing it in the second. Both lines and both replies arrived. In each transfer the receiver kept the first 49,152 bytes, including their matching digest. Files reported the pause as the service restarted shortly after the adapter returned. Each download finished with one save request, a matching length and SHA-256, and no partial file left behind. Both guests exited cleanly.

These are individual trials. The results below include separate development tests with other Tor circuits and an earlier image. Boot delays, discovery and transfer times can vary.

### Peer discovery and Files checks for 0.7.4

These trials used temporary clients on one computer. Tor paths vary between runs. The earlier 239.3-second observation measured one Global neighbor recognizing another across two separate interruptions. Private Chat had already reconnected after 48.1 seconds.

#### Finding and reconnecting peers

- A three-client trial of the 0.7.3 service took 62.92 seconds from the last Tor startup to all three pairs connected. The first optimized build with the new discovery code took 57.45 seconds. The third client found a neighbor after 24.79 seconds. [Earlier results](#release-073-checks) include a faster 0.7.3 run, so a consistent cold-start gain remains unproven.
- Run `python3 tests/global_join.py --live-tor out/bin/live --restart` to try the native test. It uses an isolated Global label, changes only a simulated route file and restarts real services after a three-second delay. In the first optimized trial the two restarted clients found a usable neighbor after 14.65 and 18.34 seconds. All links and cover indicators returned by 21.55 seconds. The following single restart took 13.13 seconds to a usable neighbor and 17.47 seconds to all links. The test also checks identity, browser permission and the selected timing mode.
- On the final candidate, the first pair connected 12.76 seconds after the second startup. The third client found a neighbor in 11.88 seconds. All pairs were up 17.66 seconds after the last startup. After a simulated outage on two clients, they reached a neighbor in 14.74 and 19.72 seconds, with all links and cover indicators back by 28.15 seconds. After a second outage on just one client these times were 20.98 and 31.26 seconds.
- In an early three-guest test a first private join stalled for 214 seconds. The new service can refresh its Tor isolation group once on an existing retry for the invited host. Another run exposed a race on a second, short outage. One end briefly showed the room as online while the other still held the old connection, and a message sent then never arrived. A local regression reproduced that failure. The service now withholds the private introduction for up to 12 seconds while the old link owns that identity. If it stays busy, the new attempt ends and ordinary redials continue. Both address orderings passed the first-message test.
- In a separate live Tor test the host was deliberately unavailable for 18 seconds after a single private join request. The link authenticated 7.87 seconds after the host opened the room. Both directions delivered chat and kept their timing choices.

#### Adapter outages on live Tor

Three diskless guests booted from the verified 0.7.3 ISO. A separate test medium supplied the candidate service and Files module in RAM. Each guest checked 28 runtime files. They used ordinary Global discovery, separate virtual adapters and one shared uplink. The host used Standard. Both other guests chose outgoing TFC. Only the host and one guest shared a private room.

- All three Global pairs connected 15.30 seconds after the last desktop was ready. The private room connected 8.82 seconds after joining.
- During a random 4 MiB transfer the two room participants lost their adapters for 36.35 and 36.88 seconds. The third guest stayed online. The affected guests saw a Global neighbor 12.65 and 17.81 seconds after their respective adapters returned. All three pairs were back 20.23 seconds after the later return, and both ends saw the same private room by 49.29 seconds.
- The first two private messages arrived in 0.22 and 0.27 seconds, one in each direction. The receiver retained its 73,728-byte prefix. Progress resumed by 50.23 seconds and the download verified at 61.43 seconds after the last adapter returned. The receiver needed only one save request. The size and SHA-256 matched and no partial file remained.
- A low-memory guard stopped the guests during the next outage, before the adapter returned. We excluded that incomplete trial from the measurements.

#### Idle traffic and file transfers

- An established encrypted loopback link on 0.7.3 and the candidate produced the same idle counts. Standard sent three 498-byte records per direction in 48 seconds (2,988 bytes total). Steady TFC sent 100 per direction in eight seconds (99,600 bytes total). These counts exclude setup, discovery, Tor maintenance and network headers. One-sided TFC, mutual consent for faster cover, cancellation, Mail and offline handoff passed.
- With the 0.7.3 service and Files code at one end and the new versions at the other, both directions passed chat, a random 1 MiB Standard transfer, 96 KiB with steady cover, switching back and a retry after a discarded block.
- Each timing compares four saves of the same random 4 MiB file on one private connection. Timing runs from request through verified save, including chat in both directions. The first and fourth runs omit the optional offer field to use the four-window limit. The middle runs allow the reader to adapt. All four transfers use Standard and the same release binary.
- `python3 tests/peer_modes.py --offline out/bin/live --delayed-lead` delays the handling of each file request by 600 ms on an encrypted loopback link. The four-window runs took 7.707 and 7.711 seconds. The adaptive runs reached eight windows and took 4.635 and 4.638 seconds. That is about 531 and 883 KiB/s respectively. A separate simulation in `python3 tests/shelf_latency.py` checked 15 delay and bandwidth combinations. Both schedules used 43 requests each.
- `python3 tests/peer_modes.py --live-tor out/bin/live --compare-lead` uses a private Tor connection without artificial delay. The final four saves took 9.853, 9.862, 10.067 and 9.831 seconds (415.7, 415.3, 406.9 and 416.7 KiB/s). The slower chat direction took 0.26 to 0.56 seconds. The adaptive reader kept four windows on this circuit. An earlier trial with the same file scheduler took 14.237, 13.655, 13.463 and 13.775 seconds, also at four windows. These trials do not establish a consistent speedup on Tor.
- A discarded experiment that always expanded to eight windows increased mean completion time from 19.30 to 37.05 seconds on another link. The final reader checks the initial round trip and the rate of arriving blocks before expanding and falls back if delivery slows. A faster schedule only helps when there is spare path capacity.

### Release 0.7.3 checks

The combined build uses the Debian filesystem, kernel, initrd, boot loaders and installer from the verified 0.7.2 release. We rebuilt the three Rust programs and Storm, regenerated all three taskbar profiles and checked the [Agent Garrett 1.1.80 package](build.md#checking-garrett-before-release) against its signature. We verified all 164 tracked runtime files and checked the compiled programs and their permissions in the image. [Verify your ISO](installation.md#verify-the-download).

- **VirGL** passed on two diskless guests booted from the release ISO, one BIOS and one UEFI, with different graphics adapters. Each used two virtual CPUs and 896 MiB of memory. Each completed ten desktop and tty2 round trips, a switch to tty3, a resize, logout and login. All 68 sampled VM window captures showed the expected display. The shell contents survived apart from the blinking cursor. The desktop ran at 1280 × 800 and 119.97 Hz, and tty2 had 160 columns and 50 rows.
- **Boot and browsing** checks also covered two diskless 2D guests, one BIOS and one UEFI. Both showed `MeshTor OS 0.7.3` with the MeshTor and nftables services active. Web opened with scripts off and showed the file download restriction under **F10**. On BIOS, `seq 100` left the last line and shell prompt visible in tty2. A separate guest opened the Tor Project’s connection check and Debian’s HTTPS site in Web with scripts off. The command-line setting started in Standard, enabled TFC and returned to Standard with zero reporting links.
- **Desktop and Web** passed 526 Python tests, five offline interface suites and the native desktop and workshop checks. In a disposable WebKit session, HTML attachments, binary files and PDFs were blocked. WebKit canceled a direct download before receiving data or choosing a destination. Enabling scripts left file saving blocked for the tested blob and data links. New tabs and cross-host redirects dropped permissions. We also exercised media, form input and page history with local fixtures.
- **Networking** passed 428 Rust tests. The offline roles test blocked external IPv4 and IPv6 on its private test interface while allowing loopback. Paired tests exercised the Standard default, one-sided and two-sided TFC, consent for faster cover, Mail and offline handoff. With the 0.7.2 service and Files code at one end and 0.7.3 at the other, both directions passed chat, mode switches, a 1 MiB file and a retry after discarding a block on loopback.
- **Global over Tor** used three temporary clients with a separate test label. The first pair connected 12.20 seconds after the second Tor startup. The third client found a neighbor 31.05 seconds after its own startup. All three had two peers and two relay connections after 34.98 seconds, or 68.91 seconds from launch including startup and a deliberate pause. Earlier trials below show how much that timing can vary.
- **Web and mesh traffic** ran together on a separate live Tor test. An intentionally delayed HTTPS request completed. The next Tor check took 1.77 seconds. A signed page of 231,400 bytes delivered its first verified text in 0.44 seconds and finished in 2.30 seconds. Revoking web access closed the session.
- **Files** transferred the same random 1 MiB file in 2.236, 0.668, 0.667 and 2.236 seconds on one loopback connection, using the earlier schedule for runs one and four and the new schedule for runs two and three. On live Tor the same order took 4.178, 4.485, 3.739 and 4.326 seconds. The private session took 187 seconds to start. A 4 MiB transfer on that connection took 11.882 seconds, and a chat message took at most 0.538 seconds in the two directions tested. Steady TFC delivered 96 KiB in 17.389 seconds. After returning to Standard, a 1 MiB file with a deliberately dropped block verified in 6.317 seconds.
- **A separate 4 MiB comparison** used a new Tor connection that was ready in 17 seconds. The same random file took 19.696, 18.895, 18.835 and 21.021 seconds from request to verified save. The new schedule reduced mean transfer time by 7.3% on this connection. Both peers exchanged chat messages afterwards. To select the earlier schedule, the test omitted the optional offer field. All four runs used the combined 0.7.3 service.
- **Private room recovery** passed on two diskless guests booted from the release ISO with a separate in-memory observer. Each guest verified 28 installed files. The Standard host sent 4 MiB to a TFC peer, whose adapter stayed disconnected for 200.25 seconds. The private link returned 10.94 seconds after reconnection, and the file verified at 29.94 seconds. In reverse, the host lost its adapter for 26.27 seconds during a 144 KiB transfer. Its link returned in 47.38 seconds and the file verified in 65.00 seconds. Both downloads kept the same 49,152-byte prefix and needed only one save request. The test initially expected a pause indication before the adapter returned. The shorter trial reported it 1.7 seconds after reconnection, when the service restarted. A separate check of the recorded events verified the route loss, unchanged partial data, restored room identity and mode, matching final SHA-256 and absence of leftover partial files.
- **Steam** tests used synthetic files and a stand-in for the game engine. The packaged Games buttons launched the expected command at three display sizes and refused to start without the firewall service. These checks did not sign in to Steam or run a purchased game. The display refresh rate alone says nothing about game frame rates.

#### Additional tests of the network changes

A separate three-guest test image used the 0.7.2 base with the same service binary, Chat and Files code as 0.7.3. Each guest booted on live Tor. The host used Standard, and the other guests enabled TFC. In each trial the receiver selected **Save copy** once. The same download retained the first 49,152 bytes, including their digest, and all four final hashes matched. No partial files remained.

| Network interruption | File size | Time offline | Time from reconnection to verified save |
| --- | ---: | ---: | ---: |
| Room host receiving | 144 KiB | 26.1 s | 47.3 s |
| Joining peer receiving | 4 MiB | 200.3 s | 44.9 s |
| Both peers | 17 MiB | 30.3 s together | 156.7 s |
| Sender only | 120 KiB | 52.2 s | 25.1 s |

The guests delivered eight direct messages. All three received three public test posts and their replies once each. The first post and original listing crossed an intermediary. After both adapters went down, private peers reconnected in about 48 seconds. One guest waited about 239 seconds for its first returning public neighbor. A further interruption occurred during that wait. All three eventually had two public neighbors. These trials do not establish a deadline for reconnecting or delivery of messages sent before a new peer joins.

### Peer speed checks for 0.7.3

Use a Linux build with the matching desktop files. These opt-in tests create fresh temporary profiles. The live tests use Tor and a random test label or private invitation. They do not join the official Global discovery group.

- `python3 tests/global_join.py --live-tor out/bin/live` starts three clients in sequence. It waits 15 seconds after the first client is ready, matching the original three-peer exercise. Compare the first usable neighbor, the final client’s first neighbor and the time from the last Tor startup until all clients have two relay connections. The wall clock also includes three Tor startups.
- `python3 tests/peer_modes.py --live-tor out/bin/live --compare` sends the same random 1 MiB file four times on one private connection. The order is earlier schedule, new schedule, new schedule, earlier schedule. The earlier schedule omits the optional offer field. Both paths keep link v6. A separate random 4 MiB file exercises the receive limit. Timings start at the request and end after a verified save. Use `--compare-4m` in place of `--compare` for only the four paired runs with a 4 MiB file. Use `--offline` instead of `--live-tor` for a loopback check.
- `python3 tests/tfc_pair.py out/bin/live out/bin/meshtor` observes encrypted record counts on loopback, including Standard idle, one-sided and two-sided cover, and mutual consent for faster cover. Tor maintenance and operating system traffic are outside that measurement.

#### Peer measurements before integration

These are service tests on one Linux host. The clients used temporary profiles and separate Tor connections. The mixed-mode and file tests use synthetic content. They do not measure independent home networks or the time to render the desktop.

| Global run | Total from first launch | First pair after second startup | Third client’s first peer after its startup | Full mesh after last startup |
| --- | ---: | ---: | ---: | ---: |
| Earlier v6 reference | 79 s | Unrecorded | Unrecorded | 41 s |
| First speed candidate | 106.84 s | 62.30 s | 44.00 s | 53.71 s |
| Revised election, optimized, first run | 202.43 s | 20.38 s | 164.08 s | 168.73 s |
| Revised election, instrumented debug build | 56.33 s | 10.76 s | 11.40 s | 16.77 s |
| Revised election, optimized, repeat | 67.67 s | 10.69 s | 12.45 s | 18.79 s |

In one diagnostic run, all three clients volunteered for the same introduction address before their lookups had finished. The revised policy lets the first failed lookup select a volunteer slot. It keeps the two public hints, existing retry intervals and single role change. Healthy introductions can still be slow. The outlier above rules out a consistent startup guarantee. In the optimized repeat, one client lost its Tor sockets at 69 seconds, rejoined at 92 and recovered a post, its linked reply and a signed listing by 93. All three links returned at 98 seconds. This exercise kept the services running.

#### Verified private transfers

With the revised service and desktop, each row used a single connection and a single random file. Each trial requested a fresh copy and checked the saved bytes. The two Tor rows used different connections. All clients ran on one host. Values below are seconds, in execution order.

| Link and payload | Earlier schedule | New schedule | New schedule | Earlier schedule |
| --- | ---: | ---: | ---: | ---: |
| Loopback, 1 MiB | 2.225 | 0.676 | 0.674 | 2.237 |
| Loopback, 4 MiB | 9.340 | 2.656 | 2.656 | 9.349 |
| Live Tor, 1 MiB | 3.410 | 3.206 | 3.720 | 3.252 |
| Live Tor, 4 MiB | 25.999 | 12.109 | 11.780 | 13.887 |

The 4 MiB live transfers reached 338.2 and 347.7 KiB/s with the new schedule, compared with 157.5 and 295.0 KiB/s on the earlier schedule. The smaller live comparison was slightly slower on average. Loopback isolates much of the local scheduling cost. Tor startup, circuit quality and congestion still affect real use. An earlier iteration took 51.457 seconds for 4 MiB on a slow connection. These observations establish no general throughput floor.

In another transfer on the 1 MiB comparison connection, 4 MiB verified in 11.113 seconds (368.6 KiB/s). Chat arrived in both directions during that download within 0.461 seconds. An intentionally missing 24 KiB block recovered during a 1 MiB download that completed in 4.573 seconds. Steady TFC verified a random 96 KiB file in 17.272 seconds. Only an explicit offer at both ends enabled faster cover in the separate timing test.

#### Idle traffic and coverage

On one idle loopback link the reference and revised binaries each sent three 498-byte records in each direction in 48 seconds of Standard mode, 2,988 bytes combined. With steady TFC both sent 100 records each way in eight seconds, 99,600 bytes combined. These samples include no Tor or OS headers. The rates, key updates, consent rules and heartbeat are unchanged. The new download allowance applies only to private blocks requested on that link. Discovery still stops at the existing neighbor targets.

In a separate Standard sample with one stable Global connection per client, external TCP counters increased by 21,976 and 66,406 bytes over 40.06 seconds, with unchanged socket sets. The earlier sample recorded 467,956 and 270,616 bytes over 40.10 seconds. Both include Tor maintenance and exclude headers, retransmissions, bootstrap and unrelated services. Maintenance is uneven and the earlier pair used a debug build. These short samples cannot predict a monthly data allowance or establish a sustained reduction.

### Release 0.7.2 checks

We used the verified 0.7.1 Debian base, kernel, installer and boot loaders. We updated the GRUB menu, rebuilt the three Rust programs and Storm, installed the signed Agent Garrett 1.1.80 package and regenerated all three desktop profiles. The ISO is unsigned. [Verify the download](installation.md#verify-the-download).

- Diskless BIOS and UEFI guests showed `MeshTor OS 0.7.2` in Terminal. Both opened Web with scripts off and showed the download restriction under **F10**. With no network adapter, Config reported that peer settings were unavailable.
- A separate Private boot reached the Tor Project check and Debian over HTTPS with scripts off. The Tor Project confirmed a Tor connection. Both the MeshTor and nftables services were active. With zero peers, `meshtor config tfc` reported Standard on first use. We enabled TFC and switched back in Terminal. Config then showed Standard.

- The combined runtime passed 496 Python tests. All five offline browser suites passed. In an isolated WebKitGTK session the [file checks](../tests/web_files.py) blocked attachments, PDFs, script-created downloads and direct engine downloads. We also ran the account fixtures, media playback, page navigation, desktop design, private startup, Mail and Chat checks. The offline firewall test blocked IPv4 and IPv6 on a virtual interface while allowing loopback.
- The release build passed 418 Rust tests with Tor support. The link tests share a process-wide limit of 16 connections. The build runs them in sequence so separate test networks cannot exhaust that limit. The relay test allows time for the sender to record a successful forward and checks that the count is exactly one. It also passed 20 consecutive standalone runs.
- With two temporary clients on one host, [Global Web](../tests/live_global_web.py) passed two Tor Project HTTPS checks while transferring a signed 231,400-byte page. The page verified in full and revoking web access closed the lease. In the offline Internet test, the gateway refused external DNS queries when the page service stopped.
- The [private room test](../tests/peer_modes.py) switched between Standard, one-sided TFC, two-sided TFC and Standard again over live Tor. Chat passed both ways. A 1 MiB transfer completed in 3.61 seconds in Standard. A second 1 MiB transfer with a deliberately missing block recovered and verified in 19.72 seconds. These are single runs on one host. The tests used synthetic data and temporary identities.
- The [paired test](../tests/tfc_pair.py) ran on the build host in a loopback-only namespace. It checked idle record counts, fast mode consent, private Files and the offline handoff. The normal OS role refused offline key generation as intended.

Both OpenGL probes compiled from the launcher archive. Steam routing tests used fixtures. This release check did not include a Steam login or gameplay, a physical hardware boot, an encrypted reinstall or a sustained frame-rate benchmark.

### Hardened Web build after 0.7.1

The [browser test](../tests/web_files.py) runs the installed WebKitGTK browser on a disposable desktop with only loopback. Run `python3 -IB tests/web_files.py --disposable` as the desktop user with an empty Downloads folder. The local HTTP fixture answers every request itself. It checks that an inline page renders, HTML attachments, binary files and PDFs are blocked, and a direct WebKit download receives zero bytes and creates no file. It also checks script opt-in, script-created links, dialog suppression and permission resets on a new tab and a cross-host redirect.

The local image used the 0.7.1 runtime with four browser files replaced. BIOS and UEFI live boots opened Web with scripts off. A separate private boot reached the Tor check and Debian over HTTPS. The offline tests used WebKitGTK 2.54.5, synthetic account callbacks and three silent video samples. These checks cover the tested paths. They do not certify the engine against unknown flaws or establish Tor Browser fingerprinting protection.

### Standard and TFC on link v6

MeshTor OS 0.7.2 starts in Standard. Run `python3 tests/tfc_pair.py out/bin/live out/bin/meshtor` to check record counts on loopback, a mixed link, two-sided cover, mutually approved fast transfers and switching back without reconnecting. Run `python3 tests/peer_modes.py --live-tor out/bin/live` to repeat private chat and transfers over Tor. This second test discards a data block at the receiving application once and verifies the resulting file and subsequent chat.

The file tests also exercise a returning peer, changed offers and source edits, storage beyond the old 16 MiB limit, cancellation, retries, destination races and malformed blocks. The [mode guide](tfc.md) explains the difference between fixed outgoing cover and a report of incoming cover.

Two temporary Linux services on one machine used a private room and the same random files throughout each run. The development binaries used link v6. Times start at the file request and end at verified save. Each column is a single run on its own connection. Changing modes kept the room open. Group chat passed in both directions in Standard, mixed, steady TFC and restored Standard.

| Verified private file | Loopback | Live Tor |
| --- | ---: | ---: |
| Standard, 96 KiB | 0.110 s | 1.091 s |
| Steady TFC, 96 KiB | 16.644 s | 17.184 s |
| Standard restored, 96 KiB | 0.099 s | 0.977 s |
| Standard, 1 MiB | 2.271 s | 6.061 s |
| Standard, 1 MiB with one discarded block | 17.493 s | 21.820 s |

The separate loopback record counter saw no Standard idle records in a 1.2-second interval. With only one sender using TFC, it saw 15 records from that sender and none from the other. Both peers using steady cover together sent about 12.45 kB/s. Idle Standard still has heartbeats, peer maintenance, discovery and Tor traffic.

For a separate idle comparison, each Global service had one stable link. Over 40.10 seconds the two Standard clients received and acknowledged a combined 467,956 and 270,616 TCP payload bytes respectively across their external sockets. The earlier v5 steady samples were 624,600 and 756,364 bytes over 40.08 seconds. Socket sets stayed unchanged. The mean rate was about 47% lower in the Standard sample. These brief samples include Tor maintenance and exclude packet headers, retransmission costs and other processes. They cannot predict long-term bandwidth, performance on other networks or web download speed.

### Earlier mandatory cover measurements on link v5

These checks used development builds and isolated discovery labels. The published 0.7.1 image has its original optional profiles.

- The two-peer loopback check measures both directions before, during and after a transfer. It checks that one offer alone leaves the link steady, that both sides send fast cover even when idle, and that either can return the active session to steady.
- The Tor Project HTTPS check passed with zero peers and while a Global peer served a signed page. The complete page verified. Revoking web access closed the browser lease.
- Global and Private-only services resolved public DNS and reached HTTPS over Tor. Disabling web access closed SOCKS and refused external DNS. A new private Internet started closed. Local names still resolved there.
- A six-node simulation sent the first post before or after the first relay became ready. Both orderings reached the five readers in 12 repeats each. A late first link previously missed one reader. The same 48-write limit applies.
- The full 3 MiB relay check opts into the fast clock on both local test legs. It verifies every byte, limits a stalled socket to 25 seconds and checks the final reply after the receiver has the file. The interactive tests use the normal clock.

#### Protected transfer measurements

The comparison used two native Linux debug builds on the same host over loopback. Timing started with a file request after the offer appeared and ended when the verified file was saved. The files each contained 96 KiB in four blocks. One was a repeated log line and the other contained random bytes. These are single local trials. The fast-minute timer and both peers' approval preceded the fast trial.

| Test | Earlier mandatory build `cfd40dc` | Steady v5 | Mutually approved fast minute |
| --- | ---: | ---: | ---: |
| Scheduled four-link cover per hour, both directions | 717.12 MB | 179.28 MB | One minute only |
| One idle loopback link, measured in both directions | 48.8 kB/s | 12.45 kB/s | Up to 996 kB/s by design |
| Two short chat deliveries | 71 and 82 ms | 62 and 80 ms | — |
| Repeated log | 5.64 s | 0.40 s | — |
| Random bytes | 5.65 s | 16.72 s | 0.41 s |
| Sealed 64 KiB packet | — | — | 0.28 s |

Steady cover saved 75% of scheduled peer bytes. The random file took nearly three times as long in steady mode. A trial at 250 ms per record saved more bandwidth but failed five existing chat, directory and game timing checks. Keeping the 80 ms interval restored those checks without changing their deadlines. The tests measure protected peer records before Tor overhead. They do not establish a speed advantage over a direct web connection.

See [the bandwidth calculation and test commands](tfc.md). These checks cover source builds. A combined ISO, physical data diodes and provider account sign-in need separate testing.

### Release 0.7.1 checks

The build used the verified 0.7.0 ISO as the base. We retained the Debian packages, kernel, boot loaders and installer, updated the GRUB menu, mesh service and desktop, and rebuilt the native weather library. The publisher compares 159 tracked runtime files in the compressed image with the tag. It also checks the installed components, all three panel profiles, the signed Agent Garrett 1.1.80 bundle and the separate desktop binary.

- In QEMU the BIOS boot opened Global and the UEFI boot opened Private. We checked the live password prompt, version 0.7.1 in Terminal, Start, and logout to the text login prompt with Super held and F9 pressed twice. These were diskless live boots. We did not repeat a full encrypted installation on this image.
- All 449 Python tests passed on an isolated display with the staged system libraries. The offline account fixtures and the Preview, Studio, Workshop and Stacks browser suites passed, along with the site pack consent checks. The mesh service build passed 413 Rust tests.
- **Steam setup is optional.** The upstream download returned HTTP 403 during testing over Tor. A local archive passed the Debian bootstrap checksum check and launched the updater on a disposable test system. We did not test a complete client update, sign-in or a Steam library title.

#### Storm while typing

We used one offline VM at a time, 1 GiB RAM, four vCPUs on separate host cores and a 1280 × 800 virtual desktop. Garrett and Storm each ran on a different guest CPU. Web, a text editor and Terminal shared the other two. The host used KVM, VirGL, an isolated X11 display and the experimental QEMU fence and scanout patches. This measures a virtual display path. Hardware displays and the standard QEMU package may differ.

Storm ran for one minute at 100% scale, 1220 × 591 scene pixels, 639,140 triangles per frame, a 64 MiB wind field and 24,576 drops. We raised Garrett, switched to Chat and typed and erased letters without sending a message. The on-time cutoff was 125 ms. The foreground interval uses host input timestamps aligned approximately to the guest clock. The full minute includes the window switch.

| Measure | Adapter A | Adapter B |
|---|---:|---:|
| Guest swaps/s, full minute | 98.841 | 109.979 |
| Lowest rolling second, full minute | 56 | 4 |
| p99 frame, full minute (ms) | 22.796 | 15.475 |
| Longest frame, full minute (ms) | 68.154 | 242.361 |
| Longest frame raising Garrett (ms) | 53.312 | 44.036 |
| Longest visible gap raising Garrett (ms) | 55.2 | 47.1 |
| Guest swaps/s during typing | 99.622 | 108.331 |
| Lowest rolling second during typing | 85 | 4 |
| p99 frame during typing (ms) | 20.717 | 14.692 |
| Longest frame during typing (ms) | 68.154 | 242.361 |
| Window changes/s during typing | 64.8 | 105.3 |
| Lowest rolling second in VM window | 53 | 4 |
| Longest visible gap during typing (ms) | 62.397 | 252.012 |
| Key echoes within 125 ms | 418/418 | 417/418 |
| On-time median / p95 / worst (ms) | 32.3 / 46.5 / 57.1 | 20.9 / 50.9 / 102.8 |
| Frames over 8,334 µs | 3,728/5,932 | 3,271/6,600 |
| Frames above 25 ms | 37 | 48 |
| Least available guest memory (MiB) | 177 | 149 |
| Successful health checks | 120 | 119 |
| CRC median / peak (µs) | 58 / 523 | 60 / 3069 |
| vCPU placement observations | 1260 | 1252 |
| Strict 120 Hz pass | No | No |

Strict 120 Hz requires every rolling second to contain at least 120 frames and every interval to fit within 8,334 µs. Neither run met that target. One input on Adapter B missed the echo deadline. The timing test cannot tell whether a late echo eventually appeared.

On the earlier development image the worst focus frames were 95.626 and 32.532 ms. The corresponding values here were 53.312 and 44.036 ms, so there was no consistent improvement. The images also had different desktops and Garrett builds. On Adapter A, the final graphics draw took 49.828 ms of the 53.312 ms frame. Weather work used 2.217 ms of CPU time.

During typing, 46 of 46 frames lasting at least 25 ms on Adapter B overlapped host samples with nested TLB page table reclamations. Only three of nine did on Adapter A. A fixed CPU calculation on B rose from a 60 µs median to 3,069 µs at its peak. The host counters are aggregate measurements aligned to the guest at roughly 100 ms resolution. They associate some stalls with the virtual machine layer but cannot prove what caused every pause.

We excluded two trials on an earlier 0.7.1 candidate. A 912 ms frame coincided with a failure to reach Chat, leaving no verified typing workload. A second trial saw an extra QEMU process in one sample. Both trials in the table passed 64 single-guest checks each. A separate run on B enabled Mesa threading and disabled vertical synchronization for Garrett only. The worst focus frame fell to 21.875 ms in that run, but the worst typing interval grew to 283.945 ms. One of 418 key echoes again missed the deadline. The release does not enable those overrides. [Reproduce the test](graphics.md#meridian-storm).

#### Experimental TFC in the 0.7.1 image

All four profiles booted in separate 1 GiB test guests with the release kernel, initrd and matching GRUB flags in diagnostic mode. These checks used direct kernel boot. Source and Destination reached the desktop with a restricted virtual NIC, the network and mesh services inactive, and loopback-only firewall rules. Global brought up its services with restricted networking. Private reached Tor with a working virtual NIC. Public DNS and proxy access stayed closed in the Private test.

Both the ordinary and masked loopback page checks passed. The release binaries exchanged ordinary v3 traffic with the older service in both host roles. An isolated two-peer Tor trial fetched a two-block Global page and checked private page updates and local DNS. An earlier development run timed out on the Global page, then two repeats passed. No live mailbox or physical one-way transfer device was tested. Read the [bandwidth costs and security limits](tfc.md).

#### Recovering from a dropped route

Two live Tor groups tested the recovery changes in a separate pre-TFC image on one uplink with independent VM networks. The final ISO uses a newer mesh service with the optional TFC changes. We did not repeat these two large groups on the combined image. We counted expected recipient deliveries, so one post to three readers counts three times.

| Trial | Posts | Threaded replies | Signed listings | Total received |
| --- | ---: | ---: | ---: | ---: |
| Seven guests, one link disconnected for 73 seconds | 58 | 42 | 38 | 138 of 138 |
| Six guests, two relays powered off 12 seconds apart | 19 | 15 | 15 | 49 of 49 |

The returning guest caught up on seven missing items within 21 seconds of the link returning. Two queued sends went through automatically. One guest took about 196 seconds to reach Tor. Replies can arrive out of order. A late joiner still saw a withdrawn listing after 22 seconds and no longer saw it by 62 seconds. Counts exclude superseded listing titles for the offline guest.

The queue lives in memory for the running session. Recent post and reply recovery is bounded to five minutes on supporting peers. After the first minute, catch-up is limited to returning neighbors without further forwarding. Listings can remain visible until their signed expiry. These trials do not establish guaranteed delivery, immediate withdrawal or capacity on independent uplinks.

### Release 0.7.0 checks

- The BIOS guest reached Global, opened the 23-entry library and loaded Hacker News over Tor. The script-free Garrett form opened in both themes. We stopped before entering a credential or starting a payment. Holding Super and tapping F9 twice returned the live guest to the login console.
- The offline UEFI guest reached Private Internet setup. Skip opened the desktop. We cancelled the logout dialog, opened Start, launched Luanti, Meridian Rush and Vesper Patrol, then confirmed logout and reached the live console.
- 415 Python tests passed on an isolated display with the release filesystem. The Storm test exercised the packaged library there and was repeated with GCC on the build host. The local account fixtures exercised key editing and callback handling. The four offline Chromium suites covered the library, themes, Studio, Workshop and design stacks. All 403 Rust tests passed with Tor support enabled.
- The build started from the verified 0.6.9 image, with its kernel, installer and boot files. We compiled the Rust executables and Storm, regenerated desktop assets and reinstalled the verified Garrett package. The Debian package status file matched the verified 0.6.5 image byte for byte. We restored its missing package records before installing the 14 additional packages for Luanti. The 845-package image passed `dpkg --audit`. This check did not exercise a disk installation or a paid AI request.
- The [publisher](../tools/publish_iso.py) checks the tagged runtime files against the actual ISO before it can release a draft.

#### Public Global test

On January 1, 2027, we [verified the 0.7.0 ISO](installation.md#verify-the-download) and ran seven copies of its network service on one Ubuntu host under WSL. Each used a separate Tor client and temporary identity. All joined the public Global network (`official-v1`) with no manual peer addresses or forced connections. Client A also passed the Tor Project’s HTTPS connection check.

**Discovery.** We timed each client from launch until it found another test client. The median was **23.17 seconds**. At the end we counted 15 links between test clients, each measured in both directions. All seven also saw the same outside session. We excluded it from the table.

| Client | First test peer | Direct test neighbors at the end |
| --- | ---: | --- |
| A | 45.66 s | B, C, D, E, F, G |
| B | 23.58 s | A, C, D |
| C | 13.67 s | A, B, D, F |
| D | 23.17 s | A, B, C, E, G |
| E | 31.75 s | A, D, F, G |
| F | 21.92 s | A, C, E, G |
| G | 20.66 s | A, D, E, F |

**Delivery.** For the [five recorded paths](../README.md#live-test-on-the-public-mesh), we confirmed each hop and timed delivery from the first relay send to receipt in Chat or acceptance of the listing. The first post and both replies used the signed public relay interface. G joined about five minutes after A and sent its post through the desktop Chat socket while F was its only neighbor. The endpoints received one copy of each message. B and E had no direct Global link. E used the listing and a separate passphrase to join B’s Internet, then verified the signed page and an update over a private connection. The listing time excludes that join and download.

**Neighbor selection.** We counted decisions with at least two eligible neighbors and a cost for every candidate. Global ranked the lowest estimated local cost first for 15 of 15 new post and listing decisions. B picked A at 481 ms for the post. When A’s cost rose to 554 ms, B picked D at 520 ms for the listing. Replies can follow known thread routes and ranked the lowest cost first in 5 of 11 decisions. These scores reflect recent reply times and queued traffic. They cannot predict the fastest path across the whole mesh.

**Provider switch.** A ranked C (516 ms) ahead of B (636 ms) and D (667 ms). We held back C’s response. A switched to B after **1.614 seconds** and verified the full **22,320-byte** page in **2.132 seconds** including the delay.

**Scope.** The test blocked sends to nonparticipants after ranking, including one first choice for a new post or listing. All confirmed deliveries were between our clients. This single run measures neither the size of the network nor typical performance across different locations.

#### Live Tor checks on 0.7.0

For these separate tests, we checked the [release ISO checksum](installation.md#verify-the-download) and extracted its network service. We ran it under Linux in WSL with temporary identities and separate, randomly named discovery groups. These tests used live Tor without joining the public Global group.

- **Browsing with zero peers.** The [Web gateway test](../tests/live_global_web.py) delayed the first TLS exchange. Both HTTPS requests passed the Tor Project’s exit check. The first connection finished on its original circuit. The second used a different exit and completed in 0.728 seconds. Disabling web access closed the route.
- **Discovery and chat.** The [peer test](../tests/live_peers.py) resolved a public name through the gateway over UDP and TCP, then fetched an HTTPS page through both proxies. Two peers discovered each other and exchanged test messages in both directions. After one disconnected, the other removed it and connected to a fresh third peer automatically.
- **Posts, replies and discovery through a relay.** Three clients connected to each other. We limited the [signed message forwarding](../rootfs/usr/local/lib/meshtor/public_mesh.py) in the test to A ↔ B ↔ C while keeping all three transport links open. C received A’s post through B. A received C’s reply through B in the same thread. C also received A’s signed listing through B and verified the invitation against A’s original network. The [earlier VM test](#earlier-test-with-a-chain-of-peers) used a chain with no direct A–C link.
- **Switching providers.** In the [three-peer test](../tests/live_quality.py), all three peers measured both neighbors. The reader estimated 0.741 and 0.939 seconds for its two links. We paused its preferred provider. The reader switched after 2.383 seconds and verified all 21,560 bytes of the signed page in 3.179 seconds, including the wait. The first provider became eligible again when it resumed.

These results describe individual connections. They don’t measure public peer availability, guarantee a faster route or establish anonymity.

### Release 0.6.9 checks

- **Boot media** — We verified the 0.6.8 ISO hash, retained its Debian packages, kernel, Tor gateway and signed Garrett 1.1.79 bundle, then rebuilt the live filesystem and boot media. We compared the release ISO’s file list, kernel, initial RAM disk, boot menu and live filesystem to their inputs. The [release verifier](../tools/garrett_release.py) checked the upstream signature, package contents and separate MeshTor desk.
- **Desktop** — Two diskless 2 GiB guests booted the release ISO to the desktop, one under BIOS and one under UEFI. On the BIOS guest we used **Super+G → Open Garrett → Sign in with Agent Garrett**. With the live form open in light and dark themes, we checked that **Tool selection**, **Agent Garrett** and **Web · Garrett** each had a distinct taskbar label and icon.
- **Automated checks** — All 326 Python tests passed on an isolated display using the release filesystem. The [window tests](../tests/account_vm.py) checked the tool selector and both sign-in window titles, key editing, local returns and an empty response.
- **Tor and sign-in** — In the networked preview the Tor Project check confirmed a Tor exit. The hosted sign-in form opened with page JavaScript disabled. The normal website login, dashboard and dashboard API returned HTTP 403 on the tested exit. We did not sign into a production customer account.
- **Connection loss** — The preview used the packaged desktop and an isolated onion service with a test subscription and simulated replies. With the network adapter still connected, stopping the guest’s MeshTor service made the next hosted chat turn report it was offline. No chat call reached the test service during the outage. Direct IPv4, IPv6, UDP, DNS and proxy checks failed and the firewall recorded drops. The chat request completed after MeshTor reconnected. No live payment or real model usage was required.

### Web development build

The [browsing and transfer tests](web-surfing.md) compare this working tree with 0.6.8. They measure when text appears, when a page finishes, whether it responds during a transfer and how much verified data arrives through a Tor connection.

### Release 0.6.8 checks

We rebuilt the boot media and live filesystem from the 0.6.7 image tree, retaining its Debian packages, kernel and Tor gateway. We compared all 18 changed files under `rootfs` against the compressed filesystem, checked the gateway digest and verified the [two Garrett components](build.md#checking-garrett-before-release) in the finished ISO.

- **Boot and access.** The release ISO reached the desktop in a 2 GiB BIOS VM and an offline UEFI VM. We selected the virtual DVD in the UEFI boot manager. Both prompted for a new password before Start. In the BIOS guest, a fresh test password authenticated the live user and allowed `sudo id -u` to return 0. The old shared password failed. The next noninteractive command required authentication again. In an isolated installation tree we checked the installed owner’s permissions and removal of live setup. We did not install to a physical disk.
- **Desktop.** All 319 Python tests passed on an isolated display. The normal and 2D launchers opened the 0.6.8 image with 2 GiB each. We opened Start with the hat and Super+Space, launched Garrett with Super+G, then switched the running dashboard from Loom to Agent Garrett to 0rcus and back. We opened Web, Friends, Mail, the page editor and the site asset dialog. The [tour](desktop.md) shows the actual guest display.
- **Accounts.** [The disposable guest tests](../tests/account_vm.py) passed five key-editing checks in each of Web and the account window, both local return paths and an empty response. The hosted Garrett login page returned HTTP 200 through Tor and displayed its form. No credentials were submitted. Account creation, a hosted CAPTCHA and a completed hosted sign-in remain unverified.

### Release 0.6.7 checks

We used the extracted 0.6.6 system as a base, kept its Debian packages and kernel, and rebuilt the live filesystem and boot media with the new desktop and Linux programs. We compared GRUB configuration, kernel, initial RAM disk and SquashFS read back from the ISO with the build inputs. We also checked the version, all 16 changed desktop files and the three Linux binaries inside the image. The Garrett verifier checked the installed files against the signed 1.1.79 package.

- **Boot and display.** The ISO reached Home in separate diskless BIOS and UEFI guests without network adapters. In an accelerated QEMU test we switched from 1280 × 800 at 120 Hz to 1280 × 960 at 60 Hz. In a 1908 × 997 window, the 25-pixel menu left 972 pixels of height. The 4:3 guest occupied 1296 × 972 pixels with 306 pixels on either side. We checked pointer positions within one guest pixel, saved a mode, and let the 15-second timeout restore the old mode in a separate trial. These checks cover GTK 3 on X11 with VirGL.
- **Local checks.** All 399 Rust tests and 308 Python tests passed. The Python suite ran on a private GTK display. The site pack tests passed. We exercised the cross-site Back and Forward controls over Tor, and confirmed that switching away from Web dismissed the tooltip window. We used synthetic key material in WebKit and checked the local authorization return. We opened the hosted forms through Tor. We did not complete a live signup or verify acceptance of a third-party challenge.
- **Switching windows.** We cycled Mail, Tools, Web and Home in an accelerated 2 GiB guest with four virtual CPUs. Xorg consumed most of the measured CPU time during switching. In two runs with the previous Tools behavior, median time from a window activation request to Tools gaining focus was 184 and 179 ms. With the new automatic buffering, the medians were 108, 116 and 108 ms. These were controlled comparisons on the same 0.6.6 base. Focus time excludes the time to paint the last pixel. Host load can still cause stalls.
- **Tor and Global.** The [gateway test](../tests/live_global_web.py) delayed the first TLS exchange. With zero peers and again during a signed Global download, the first request completed. In those two runs the next connection used a different exit and took 0.829 and 0.744 seconds respectively. The page verified and disabling Web revoked the route. Three controlled slow-stream tests changed the next connection after 2.003, 2.003 and 2.011 seconds. The separate [three-peer test](../tests/live_quality.py) paused a provider and verified delivery from the remaining provider. These checks exercise recovery. They cannot predict exit choice or browsing speed on another network.

### Release 0.6.6 checks

We started with the published 0.6.5 ISO after checking its SHA-256. All 115 desktop and system files compared with the release tag matched. We kept the Debian packages and Rust programs, applied the new desktop files, regenerated the window, taskbar and icon profiles, reinstalled the verified Garrett 1.1.79 bundle and rebuilt SquashFS and GRUB media. We compared the kernel, initial RAM disk, boot configuration and compressed filesystem read back from the ISO with the inputs.

- The final image booted to Home in separate offline BIOS and UEFI guests. In Web we clicked the middle title-bar button to restore and maximize, opened **Create Internet**, then opened both **Publish a page** and **Share site assets** while offline. **Ctrl+M** opened Mail from Home. A request without an active network stopped at the gateway check.
- All 290 Python tests passed on an isolated virtual display, including the automatic Home buffering and user override cases. The local browser preview passed at 1280, 800, 360 and 320 pixels. It covered all three editors, a draft that survived reconnecting, 22 library entries and theme switching. The site pack checks passed.
- Separate live Tor checks reached the BBC News, Ahmia and SecureDrop directory onion services. We created a keyless Guerrilla Mail inbox and read its welcome message through MeshTor. These checks describe a single run. Services can change their addresses or refuse Tor connections.
- The native mail window opened a sample message, prepared a reply and switched to Sent with a simulated provider. Fixtures covered creating and reopening an AgentMail mailbox, Gmail message encoding, temporary inbox expiry, redirects and network changes. No external email was sent. We did not test account credentials or delivery with AgentMail, Gmail or Temp-Mail.io.
- The [tour](desktop.md) uses captures from the booted image. The inbox and reply examples use sample data, the device page uses the offline preview and the installed layout uses the installed-mode UI on a private display. The encrypted installation and frame-rate results below belong to their original releases.

### Release 0.6.5 checks

The combined image uses the verified 0.6.4 Debian filesystem as its base. We rebuilt the MeshTor binaries with the locked Rust dependencies, installed 56 additional Debian packages, applied the changed desktop files, regenerated icons and desktop profiles, and rebuilt the compressed filesystem and GRUB boot media. The package list has 831 entries. We checked the new source files against the SHA-256 values in Debian's authenticated indexes.

- All 385 Rust tests and 280 Python tests passed. We ran the Python suite inside the assembled Debian tree on a private virtual display. Rain's shader coverage passed at all 17 offsets.
- The offline browser preview passed at widths of 1280, 800, 360 and 320 pixels. It checked the active category underline, theme changes, local navigation and private pages without external requests. The site asset import and consent checks also passed.
- We checked the embedded Agent Garrett 1.1.79 files against its signed Linux bundle and compared the kernel, initial RAM disk, boot menu and SquashFS read back from the ISO with the build inputs.
- The [media test](../tests/web_media.py) uses short synthetic clips with silent audio tracks, a user gesture and a sandboxed, ephemeral WebKit view. Each clip must finish and display at least five distinct pictures. On the assembled filesystem, WebM, MP4 and fragmented MP4 displayed 13, 13 and 14 sampled pictures respectively. WebKit reported missing WebVTT encoding and the optional H.264 parser. Some subtitles or streams may fail. This check covers local decoding. Streaming services, DRM, audible output and Tor throughput were outside its scope.

The 1 GiB VirGL guest booted the same ISO with networking disabled. All three clips also played to completion there, with 14 sampled pictures each. One initial QEMU screen capture request failed before the workload began on the accelerated display. We restarted that guest and ran the measured trials without QEMU screenshots. The independent X11 pixel observer remained active. The [measurements and raw frame logs](benchmarks.md#meshtor-os-065-on-1-gib) include the slow periods.

#### Boot and desktop

We booted the ISO under BIOS and UEFI. In a 1 GiB UEFI guest without a network adapter, the private session reached Home and four services were active. The installed Chat relay, Web, MeshTor service binary and desktop icon matched the build hashes. The guest reported the new libav package.

In Web, we pasted and copied text using the address bar shortcuts and the toolbar buttons. For the button test, we replaced the clipboard contents after pasting, then confirmed that Copy restored the selected text. F10 opened the borderless Page button’s menu. Page rounding was off by default.

We installed from the ISO to a blank 13 GiB virtual disk with 2.5 GiB of RAM and no network adapter. The installer finished and locked the disk. We removed the ISO, booted from the disk, entered the disk passphrase and signed in as `user` with a different password. The root filesystem was ext4 on `/dev/mapper/meshroot` inside a LUKS partition. Private mode persisted. The local portal ran as the signed-in user and returned HTTP 200. No system services reported failures.

#### VM defaults and staging

The standard Windows launcher booted the verified image with 2,048 MiB, four virtual CPUs and VirGL at 1280 × 800. The 1 GiB performance runs used an explicit memory setting. A separate staging test copied the 1,135,112,192-byte 0.6.4 ISO inside WSL, checked it against its published SHA-256 and measured zero resident pages of that private copy immediately afterward. Cache advice depends on host support. This test does not measure the Windows source file or the RAM needed during use.

#### Three guests on the release image

We checked the ISO checksum before and after the test. All three 896 MiB guests ran the release kernel, boot files and production applications with temporary test controls in RAM. We verified 19 files in each guest. The peers used a separate discovery group over live Tor.

All three guests connected directly to each other. Ordinary chat and replies passed, and a separate observer saw signed second-hop messages. For the relay check, an external filter hid direct public messages between A and C from the receiving applications. All three physical links stayed up. The observers confirmed signed posts and replies through B in both directions. C discovered A’s public Internet through B, joined and verified the owner’s initial and updated content.

With the filter removed, B sent a private invitation to A. Cancel, reopen, rejection of a wrong passphrase, successful join, private room code delivery and two-way chat passed. C received no private messages or invitation codes. A and C both saw B’s public listing. C joined and verified B’s page.

We switched to 1024 × 768 at 60 Hz, rolled back to 1280 × 800 at 120 Hz and restored the graphics settings. Changing volume, muting, unmuting and test playback worked. Both channels in the captured WAV contained a signal. The test did not cover physical speakers, microphones or multiple monitors.

#### Earlier test with a chain of peers

The Chat integration test used three 896 MiB development guests over live Tor. Test-only limits formed an A–B–C chain without a direct Global A–C link. Both endpoints posted and replied through B without duplicate lines. C discovered A's listed Internet and joined it separately, then verified the owner's initial and updated pages. B sent a private room invitation only to A. Cancel, retry, rejection of a wrong passphrase, successful join and two-way private chat passed. C received no private invitation, message or code.

The network run used the development overlay with the new relay and transport. Presentation changes came later. The distribution contains no test topology limits. A separate [simulation](../tests/public_mesh_scale.py) checks forwarding budgets on ideal graphs. It does not predict live network size or delivery rates.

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
