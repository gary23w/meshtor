# MeshTor OS daily desktop

This is a local, unsigned 0.6.0 development build for x86-64. The published 0.5.0 ISO and the [earlier preview](frontier-preview.md) have different browser defaults.

## Start here

Boot **Start MeshTor OS live** for a temporary desktop that joins Global. Choose **Private networks only** to use Tor without joining Global. **Offline peers on a local network** has no Internet gateway. The disk installer erases a selected target and is unnecessary for a trial. Save important work from a live session before shutdown.

| Task | How |
| --- | --- |
| Type a URL immediately | Press Super+B, or Ctrl+L on the launcher. The address field opens before a web renderer starts. Submit a complete HTTPS or v3 onion address. A submitted address can wait up to 45 seconds for Tor. Edit or press Esc to cancel. |
| Open the current Internet and onion library | Choose **Internets**, run `web`, or press Alt+Home. Returning home closes the active site session. |
| Use tabs | Ctrl+T opens a new tab. Ctrl+W closes it. Ctrl+Tab, Ctrl+Shift+Tab and Ctrl+1 through Ctrl+6 switch tabs. Drag the tabs to reorder. Six tabs per window limit memory demand. |
| Read a page on a slow circuit | Open **Page** with F10 and choose **Text only**, or press Ctrl+Shift+R. Ctrl+I toggles images. F6 shows the current page’s local timings. |
| Use the editor | Open **Studio → Neovim**, or run `nvim` in a terminal. Neovim, Geany and Python work offline. |
| Ask Garrett to work with you | Select **Garrett** on the launcher or press Ctrl+G there. The `agent-garrett` and `garrett` commands open the same controls. |

## Web compatibility and privacy

Regular tabs load images, JavaScript, site storage, user-initiated media and third-party HTTPS resources by default. This is a compatibility choice. A script can measure the browser and third parties can observe a visit even when the traffic goes over Tor. The [Tor Project explains the limits of other browsers over Tor](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/).

Use F10 **before** loading a sensitive destination. Uncheck **Third-party HTTPS resources** for first-party scripts only. Uncheck **JavaScript and media** to stop scripts and third-party requests. **Text only** also blocks site styles, images and form submission. Preferences apply to the current tab. A new regular tab starts in compatibility mode. Changing script permissions reloads the page in a new temporary session. It cannot retract requests already made. **New private session** keeps the settings and resets this site’s data and connections. The exit address can remain the same.

Every destination still needs the current Internet’s web permission and a MeshTor route. The gateway creates a new isolation group when the scheme or hostname changes. Cross-site navigation never replays a POST body. A network switch invalidates existing connections. The local directory and assistant sign-in each have separate views. WebKit sandboxing, certificate checks, third-party cookie blocking, UTC, English, viewport sizing and restrictions on device APIs stay enabled. The gateway does not share browsing sessions with peers. Some sites still require unavailable features such as WebRTC, WebSockets, embedded frames, downloadable fonts or DRM. Use HTTPS for the public web. Plain HTTP is limited to valid onion services.

## Agent Garrett and Neovim

[Agent Garrett](https://github.com/gary23w/agent-garrett) 1.1.78 is installed under `/opt/agent-garrett` with its upstream license. The [build step](../install-garrett.sh) checks the SHA-256 of the Linux archive. The package is separate from the Debian package manifest. The desktop launcher starts it only when requested and binds its local service to loopback. The package runs as the desktop user. Normal network restrictions still apply.

1. Select **Create account** to reach hosted email registration, or **Open Garrett → Sign in with Agent Garrett** to authorize this installation. In 0.6.7, use email or choose **Private keys** in the dedicated account window. The [desktop guide](desktop.md#copy-and-paste) covers copying and pasting inside the VM. It allows the account host only and will block navigation to third-party identity providers. The local callback requires the registered address and matching one-time state. The upstream app handles PKCE and profile storage.
2. For remote assistance with your workspace, check **Enable MeshTor desktop and browser tools for this session** before opening Garrett. A temporary local socket connects the harness plugin to the desktop. It can list installed apps, launch them, arrange windows and use a separate browser marked **GARRETT**. It can create, select, read, search, follow links in and close those tabs. The browser tool does not expose personal tabs or the sign-in window. Managed tabs block scripts, third parties and downloads.
3. Check **Also edit code in Neovim** for a visible editor in `~/Projects/Garrett`. Try asking *Open hello.py in Neovim, write a small Python greeting, and leave it open for review.* The tool handles one simple filename at a time. Changes go into a Neovim buffer. A revision check rejects stale edits. Press Esc then `:w` and Enter to save or `u` to undo in normal mode. The bridge cannot issue arbitrary editor commands. It rejects hidden files, paths outside the project and linked files.
4. Restore the MeshTor control window and choose **Stop control** to disconnect the dedicated tools. Neovim stays open for review. Quit the upstream app to end its own tools. Closing the account window does not sign you out of the harness.

**Trust boundary.** The checkboxes control these integrations. They cannot sandbox a program with other tools running as the same user. A hosted conversation can send prompts, page text, program names, code and tool results to Garrett and its providers. Signing in associates activity with an account and service charges may apply. Keep secrets out of the shared workspace. Web content can contain malicious instructions. Review tool actions and code before running anything. The local profile under `~/.local/share/garrett/data` persists on the installed system. Rebooting a live session clears its local profile and cannot remove remote records.

## Measurement notes

The test image used the existing 0.6.0 preview kernel, initrd, Rust binaries and Debian root, plus 11 Debian packages, the pinned Garrett archive and the updated desktop files. The daily ISO contains 770 Debian packages. These checks are from local KVM guests. They do not certify bare-metal performance, installation on new hardware or complete protection from fingerprinting.

In the original QEMU standard VGA setup, a new WebKit view produced input delays beyond the 620 ms sampling limit. A disposable diagnostic guest caught the main thread waiting on XSync. Disabling individual input or accessibility components failed to clear it. The [two-guest launcher](../tools/live_pair.py) now uses VirtIO graphics. The live session repairs undersized modes on a single VirtIO virtual display. Older standard VGA configurations can still stall. Relaunch with `-vga virtio` to change adapters.

A final clean-image test used synthetic keystrokes through QEMU GTK and sampled the guest framebuffer. These measurements include sampling overhead and exclude physical keyboard and host display latency. Each row has 15 samples.

| Input target | Median | Maximum |
| --- | ---: | ---: |
| Address field during initial Internets load | 15.4 ms | 34.5 ms |
| Address field with a live Debian page | 16.2 ms | 26.3 ms |
| New tab | 16.0 ms | 17.3 ms |
| Terminal while Web was open | 15.7 ms | 17.1 ms |

Two disposable guests with independent Tor clients ran [the launch test](../tests/web_launch.py) with compatibility enabled. The address field mapped in 157 and 141 ms, with 37 and 36 MiB proportional memory before the first renderer. The earlier preview used 339 and 348 ms and roughly 280 MiB. Timing starts at the Python entry point. These are small samples across different circuits.

| From submitting the address | Guest A | Guest B |
| --- | ---: | ---: |
| Debian first document | 2.73 s | 1.63 s |
| Debian finished | 6.91 s | 5.17 s |
| Tor Project connection check, confirmed Tor | 2.48 s | 1.39 s |
| Tor Project onion first document | 3.89 s | 3.31 s |
| Tor Project onion finished | 9.33 s | 6.68 s |

A second pair ran a test-only check for at least 40 characters of laid-out text intersecting the viewport. It sampled in a separate WebKit script world and reported only elapsed times. No page content was retained. This approximates readability. It cannot measure display latency, whether text is useful or whether a page is interactive.

| Destination | Guest A text / finish | Guest B text / finish |
| --- | ---: | ---: |
| Debian | 4.98 s / 7.44 s | 4.03 s / 7.98 s |
| Tor Project onion service | 3.13 s / 6.28 s | 3.08 s / 6.50 s |

See the [three-guest experiment](peer-loading.md) for separate measurements of verified content delivered by peers. Ordinary site requests in this build still use the browser’s own Tor connection.

The older scripts-off and images-off preview finished Debian in 1.79 and 2.04 seconds. Faster local interaction does not imply faster network completion. One earlier test of example.org did not return the expected text. The subsequent [privacy suite](../tests/web_vm.py) passed the example.org transition, isolation, disabled-script fixture, revocation, redirect and stale-route checks.

Both guests passed the [Garrett VM exercise](../tests/garrett_vm.py) using fresh local test accounts. It checks the installed plugin registry and exercises the packaged harness through the authenticated MCP call route using a disposable discovery file. It verifies app launch, window management, two tabs, verified Tor access, page reading, links, Neovim edits, stale edit rejection and revocation. Hosted registration and OAuth sign-in reached their email forms over Tor. No real credentials, paid model call, email delivery or signed-in hosted model turn were tested. The live image has no test account, discovery fixture or diagnostic output.
