**[Download MeshTor OS 0.6.7 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.7/meshtor-os-0.6.7-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.7/SHA256SUMS) · [Installation guide](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/installation.md)

### Faster recovery on Global

A slow peer no longer has to hold up an entire page. MeshTor can keep verified blocks and request the missing ones from another peer offering the same signed page. Your computer measures its own connections. It shares no scores or browsing history with peers. [How Global switches providers](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/global-pages.md#how-global-switches-providers)

In **Web**, a slow HTTPS response on Global can move the next connection for that tab and site to another Tor circuit. Active transfers stay open. Peer downloads can ease off while the browser catches up. This also works with zero peers. A new circuit may use the same exit or be slower. A site can still recognize your session. [What changes and what stays private](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/privacy.md#how-global-handles-a-slow-website)

### Desktop and sign-in

- **Display** shows the size, refresh rate and aspect ratio under trial. Choose **Keep changes** within 15 seconds or let the old mode return. The [0.6.7 QEMU launcher](https://github.com/gary23w/meshtor/releases/download/v0.6.7/meshtor-launcher-0.6.7.zip) keeps an accelerated desktop centered at its original proportions on Linux and WSLg. Use the updated launcher as well as the ISO. [Host requirements](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/build.md#trying-a-build)
- **Web** follows tab history across eligible sites. Back stops at the first page. Home returns to Internets and clears the tab’s history. Web keeps the last 32 eligible addresses in each direction in memory.
- **Web and Mail** dismiss stale tooltips. Clicking an onion library card leaves keyboard navigation available without a stuck selection. On accelerated VirtIO, automatic buffering now covers Tools as well as Home.
- **Agent Garrett** offers private-key setup in the sign-in window, keeps the return to the desktop app and shows the HTTP status if the provider declines. In Web and the app, dedicated controls copy each key and paste the sign-in key for confirmation. Save the keys separately and clear the clipboard. Provider verification still applies. [Desktop tour](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/desktop.md)

![Loom previewing a 4:3 desktop in a wide QEMU window](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.7/docs/loom-display-fit.png)

Boot the new image to update a live session. Save your work first. **Reinstalling erases the selected disk.** [Update instructions](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/installation.md#updating-a-system)

### Verification

The ISO booted to Home under BIOS and UEFI. The release checks included 399 Rust tests, 308 Python tests, a real Tor connection with and without a concurrent peer download, and a private-key exercise with synthetic credentials. We did not complete a live account signup. [Test details and limits](https://github.com/gary23w/meshtor/blob/v0.6.7/docs/testing.md#release-067-checks)

The ISO is unsigned. Compare its SHA-256 with an independently trusted copy. The launcher ZIP is listed in SOURCE-SHA256SUMS.

```text
f31aa312b713d8ede8e41303271db9ca53d55bf0bd6137388d7cc7c97e060e68  meshtor-os-0.6.7-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.7/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.7/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.7/SOURCE-SHA256SUMS).

- [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.7/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
