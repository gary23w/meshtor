# MeshTor OS 0.6.0 desktop preview

This local x86-64 preview builds on the 0.5.0 release. It runs from a live USB or an empty VM. The installer erases a whole disk. Keep your current system and backups until you have verified your hardware and workflows. Secure Boot and ARM devices are outside this build.

![The 0rcus launcher in a live session](frontier-home.png)

## Check the image

The local image is `meshtor-os-0.6.0-preview-amd64.iso` (1,062,524,928 bytes). The matching list contains 759 packages. The ISO is unsigned. Verify with `sha256sum --check SHA256SUMS` from the preview output directory, or use `Get-FileHash -Algorithm SHA256` in PowerShell. The expected SHA-256 for this build is

```text
56f66cc8ed7b8745d342d4a76a75c190e46205299a0e26394d2743cd1878f30c
```

## First five minutes

1. Boot **Automatic global mesh** to join over Tor. Web browsing works with zero peers once Tor is ready and web access is enabled. Select **Private networks only** at boot to disable Global discovery. Offline LAN is a separate boot option where local addresses are visible.
2. Choose **Internets** for HTTPS, v3 onion sites and the current Internet's signed pages. The address bar takes HTTPS hosts and onion addresses. The field inside the start page handles private `.mesh` pages. A change of Internet closes the old site and its proxy connections.
3. Open **Studio** and give a project a name. Pick Python, C, Orbit catch or Integrity lab. Geany opens the source and Terminal opens the project directory. The run command stays in the generated README. Each starter works without a network. No existing directory is overwritten.
4. Open **Applications** to launch locally installed desktop apps. Type a name and press Enter. Search works offline. Open **Software** for additional Debian packages. A live session discards changes at shutdown. An encrypted installation retains projects, settings, installed software and saved networks.
5. Open **Settings** to switch 0rcus and Standard, change launcher text size and contrast, run the Orca screen reader, open sound controls or inspect graphics and controllers. Older chat and games windows keep their colors until reopened.

| Shortcut | Action |
| --- | --- |
| Super+Space | Bring the launcher forward |
| Super+B | Open a fresh MeshTor Web window |
| Super+E | Open Files |
| Ctrl+Alt+T | Open Terminal |
| Super+Alt+S | Toggle Orca |
| Ctrl+K in the launcher | Search applications |
| Ctrl+L in the launcher | Open Web with the address bar focused |
| 1 through 6 on Home | Open a quick launch tile |
| F1 in the launcher | Open Privacy |
| Ctrl+L, Ctrl+F in Web | Focus the address bar or find text |
| Ctrl+I | Load permitted images for the current site |
| Ctrl+Shift+R | Toggle Text only |
| Ctrl+N | Start another Web window |
| Alt+Home | Close the site session and return to Internets |

![Studio after resizing a running guest to 800 by 600](frontier-compact.png)

The second live guest used the Standard theme. Both screenshots show a direct connection between the same two machines.

![The Standard theme on the other live guest](frontier-standard.png)

## Browser choices

If Tor is starting and the current Internet allows web access, submit an address or choose **Open when Tor connects** in the onion library. MeshTor Web keeps one validated address in memory for up to 45 seconds. Editing the address, pressing Escape, choosing Cancel, going home or switching Internets discards it. Turning web access off also revokes pending requests, even if it is quickly turned on again. No address is sent while waiting. Offline LAN and private DNS-only Internets do not queue websites.

![A submitted address waiting for the first connection](frontier-connecting.png)

The default view keeps first-party layout and defers automatic images. Some sites leave empty space for pictures. **Load images** asks WebKit to fetch permitted pictures for this site without restarting the page. Changing hosts, renewing the session or returning to Internets drops this permission. Scripts and third-party resources start off. Turning on scripts creates a fresh session and can make a user more identifiable.

**Text only** is optional and lasts for this window. It uses a bundled reading stylesheet, denies site styles, scripts, images, media and form submissions, and keeps links usable. Toggle before navigation to start in this mode. Changing it while visiting a page opens a fresh session and reloads the address. Unsaved form data is lost. Turn it off for interactive pages. Either choice may produce a distinctive request pattern.

For the requested public HTTPS host the gateway uses [Arti’s optimistic streams](https://docs.rs/arti-client/latest/arti_client/struct.StreamPrefs.html#method.optimistic). This lets TLS begin while the exit is connecting. A failed exit connection can surface as a later browser error. No speculative site requests, duplicate fetches, shared peer caches or new web exits are introduced. This option excludes onions, third-party hosts, ordinary SOCKS, APT and HTTP CONNECT clients. The firewall, Tor-only hostname resolution, site-scoped listener and independent browser isolation groups stay in place.

There is no independent audit or Tor Browser fingerprinting equivalence. WebKit has a different fingerprint. Web access, signed mesh pages and chat have different audiences. Peers can save messages. Login accounts, uploaded files and optional software can identify you. Read the [Tor Project guidance on using other browsers](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/) before high-risk use.

## Everyday work

- **Code** with Geany, Git, Python 3, virtual environments, TinyCC and Make. In a Python project run `python3 -m venv env`, then `env/bin/python main.py`. A C project builds with `make` and runs with `./hello`. Git commits can include your identity. Review name and email before sharing. External registries and online games that require direct connections may fail.
- **Check your own files** in Privacy. Paste a trusted SHA-256, choose a local file and wait for a match. The checker streams the file in small blocks and rejects symlinks, device files and detectable changes during a read. A checksum and a download from the same untrusted source do not establish authenticity. The Integrity lab lets you modify a sample and detect the change offline.
- **Play or build** games with the included puzzles, Sunless Reach and Orbit catch. Space starts and pauses Orbit catch. Use the left and right arrows to collect falling embers. Create a copy in Studio to change speed and gravity. Settings opens a joystick test and local OpenGL and Vulkan summaries. Software rendering can be slow. No proprietary GPU driver installer or direct game-network exception is included.
- **Install software** from the Software catalog or run `apps` in Terminal. Boot **Owner session** for temporary live administrator access or use the login password on an installation. The normal live session keeps root locked. For example, `apps --install lint` selects ShellCheck. Review the package list before approving. When a desktop app is installed, look under Applications. Command-line packages run from Terminal. Use Refresh in Software to update the installed badges.
- **Save work** on a verified encrypted installation. The login can unlock a running session while the disk is already unlocked. Power off to close the encrypted volume. Boot files remain readable. Applications run as the same desktop user and can read that user’s files. Installing a package expands the system you must trust.

## Repeating the checks

The offline Python suite runs with `python3 -B -m unittest discover -s tests -p 'test_*.py'` on Linux. For Rust, `bash build.sh` stages the vendored source, runs the locked release tests with Tor enabled and builds the binaries. Follow the [build instructions](../README.md) to assemble an image.

For measurements, copy only the browser probes to a disposable test guest alongside the installed browser modules. Use the desktop account. Run `python3 -I -B /usr/local/lib/meshtor/web_speed.py --disposable` once for the default mode. Add `--full` for automatic images or `--text` for Text only. Repeat on fresh boots and rotate the order. Each page record carries a monotonic timestamp, site label, success flag, completion milliseconds, document commit milliseconds, resource count and image count. The timers sample GTK callback delay, not interactive rendering speed. Run `web_vm.py --disposable` separately because its final network switch disables web access.

## Live Tor measurements

The first timings below compare 0.5.0 with instrumented development builds during this iteration. They come from independent diskless QEMU/KVM boots with two vCPUs and 2 GiB of RAM per guest. The same script verified response content in memory. The Tor check had to return true. Tests included a foreground page, a repeated load, a switch to another site and a v3 onion page. No route, relay or exit was selected by the test. Each cell shows the two observed times in seconds.

| Document | 0.5.0 images on | Preview default, first pass | Preview images on, second pass |
| --- | --- | --- | --- |
| Debian HTTPS | 4.484 / 8.107 | 2.308 / 3.226 | 3.402 / 13.272 |
| Debian reload | 1.223 / 1.409 | 0.958 / 1.072 | 0.775 / 1.785 |
| Tor connection check | 2.246 / 1.948 | 1.271 / 1.084 | 0.752 / 0.843 |
| Tor Project HTTPS | 8.176 / 11.053 | 2.522 / 4.870 | 3.428 / 3.831 |
| Tor Project onion | 9.666 / 12.109 | 5.322 / 4.625 | 7.312 / 7.030 |
| Onion reload | 6.095 / 5.943 | 0.749 / 0.801 | 6.319 / 5.456 |

These are navigation-to-load-finished times. They exclude Tor bootstrap. The gateway was ready 2.209 and 2.100 seconds after starting the baseline browser and 16.752 and 3.326 seconds after starting the preview browser on fresh guests. The longer cold start matters. For Debian the first document commit was 1.156 and 1.926 seconds on the baseline versus 1.303 and 2.424 seconds on the preview. The time at which useful pixels appear was not instrumented.

With the lighter default we counted **7 instead of 23** resource completions on Debian and **3 instead of 21** on both Tor Project pages. Clicking Load images retrieved images without a new top-level commit. The next origin returned to images off. Find-in-page matched before the reveal. There is no byte-count or throughput claim. The browser deliberately fetches less content. Full-image results varied and the small sample cannot isolate a universal gain from overlapping the HTTPS connection.

We also tried images on first on another pair of guests. Debian completed in 9.733 and 7.090 seconds and the onion page in 7.209 and 6.846 seconds. A counter in that early run shared the name of the image preference. Its image totals and reveal check were discarded. The table above comes from the corrected counter.

### Optional text mode

On two additional fresh boots the reading view loaded one resource per document in these tests. Debian took 2.453 and 0.955 seconds. Tor Project HTTPS took 4.074 and 1.928 seconds. The onion page took 3.767 and 3.576 seconds. One Tor check failed before commit, then succeeded on retry. The other succeeded on the first attempt. The subsequent default-view onion visits on those same guests took 5.865 and 11.426 seconds. The host control connection stalled during that run. Both guest logs recorded completion. Treat these as exploratory measurements.

The resource probe was adjusted to release its reference to each former WebKit view. With that adjustment the reading view measured 333 and 318 MiB proportional memory on the Tor Project site and 260 and 254 MiB after returning home. On the following normal pass those figures were 327 and 338 MiB on the site and 259 and 260 MiB at home.

## Clean image tests

Two 2 GiB guests booted the final image, one with BIOS and one with UEFI. Each used a separate user-mode network and its own Tor instance. The guests automatically discovered each other in Global. A local check compared temporary salted digests of the two addresses in opposite directions using the desktop control socket. Both matched and the two identities differed. The check did not post public messages, record peer addresses or add a discovery service.

Across these boots, Super+B opened Web and Ctrl+L from the launcher opened Web with the address bar focused. Switching to Standard changed the running launcher. On earlier clean builds we saw the Web toolbar change themes too. We also verified that Studio preserved a project name during a change to 800×600, that **Internets** and **1** opened the browser, and that a live Owner session installed and ran ShellCheck 0.10.0 over the configured MeshTor SOCKS proxy. The latter used the same installer helper shipped here. Debian signatures stayed enabled. A regular live user was not granted administrator access.

We booted both guests with their virtual Ethernet links down. We submitted Debian in the first window and canceled a different address with Escape on the second. After both links came up, the first was still waiting at 10 seconds and showed Debian at the 28-second observation without a second submission. The second was still on the local library at 42 seconds with Tor connected and a blank address bar. It then loaded Debian in Text only on request. These are observation times, including the initial Tor connection. This check did not intercept or log packets.

On another fresh pair the first guest selected the Tor Project entry from the onion library with the link down. After **Open when Tor connects**, the onion site was visible at the 25-second observation after link-up with scripts off. The other guest loaded Debian over HTTPS. The reciprocal peer check passed on both pairs. A prior test attempt targeted the launcher before the browser opened and inadvertently powered down a disposable guest. We discarded that attempt and checked the screen before selecting the site.

The builder checked the Openbox XML, file permissions, package manifest and the absence of desktop and browser probes. Files read directly from the compressed filesystem matched the source and local gateway binary. Both Linux and Windows independently computed the same SHA-256. A package cache was used to assemble this preview. The project’s clean builder still resolves packages from the Debian archive, so another build can differ.

## Encrypted installation

The persistence test used the build immediately before the browser wait change. The installer and project save code match this preview. The test used a fresh 14 GiB virtual disk and no network adapter. The installer reported all five stages complete, closed the volume and powered down. Without the ISO the machine prompted for the disk passphrase and then for a separate user login. We selected Offline LAN mode.

An earlier hard stop exposed a zero-byte Python starter. Studio now flushes the file and containing directories before opening the editor. It does this on a worker thread. The launcher also flushes preference writes before replacing the previous file. This covers newly created starters and the launcher’s own settings. Save changes in other applications and shut down normally. A disk passphrase protects the root filesystem while locked. Boot partitions remain readable.

On the corrected image the guest was stopped abruptly about three seconds after creating a Python project. On the subsequent UEFI boot with 1.5 GiB of RAM, the encrypted root mounted at `/dev/mapper/meshroot`. The 207-byte source ran and printed all three lines. The saved Standard setting survived and nftables was active. A normal power-button shutdown took two seconds. This was a virtual power interruption on one guest. Physical drive caches and different filesystems can behave differently.

## Privacy and desktop checks

The local checks passed 369 Rust tests and 53 offline Python tests. Shell syntax and the bundled browser JavaScript syntax also passed.

On the instrumented development build, both fresh privacy-test guests verified four live loads each including the Tor check and the onion page. One connection check needed a retry. A 25 ms GTK timer was late by 4 ms at the 95th percentile on both guests. Maximum delays were 116 and 138 ms. The browser process tree used 315 and 316 MiB proportional memory after the example page and 249 and 274 MiB after returning home. These measurements exclude the rest of the OS.

The probes confirmed separate ephemeral contexts, process sandboxing, scripts off by default, site reset, blocked device APIs, restricted ports and hostnames, redirect handling, a controlled local refusal and retry, and closure of an established test socket after an Internet switch. Each guest visited all launcher sections, changed themes six times, ran a C starter, created a Python environment, ran the file-integrity exercise, initialized a local Git repository and started the game. OpenGL and Vulkan enumeration and the audio services passed on these VMs. Orca listed the GTK launcher and terminal in an interactive check. Physical audio, controller input, proprietary GPUs, Wi-Fi chipsets and assistive reading quality require separate device testing.

The guest checks in [web_speed.py](../tests/web_speed.py), [web_vm.py](../tests/web_vm.py) and [desktop_vm.py](../tests/desktop_vm.py) are for disposable instrumented live images only. The privacy test creates a local unlisted Internet with web access off. The desktop exercise changes theme. Keep these probes and serial instrumentation outside any image used for normal work.
