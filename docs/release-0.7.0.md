**[Download MeshTor OS 0.7.0 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.7.0/meshtor-os-0.7.0-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.7.0/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.0/meshtor-launcher-0.7.0.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/installation.md#first-boot)

### What changed

The **Internets** page has its thin globe again. **Hacker News** is in the first row and under **News**. MeshTor shows the destination before you connect. It opens the public HTTPS site through Tor. The other 22 entries use onion addresses.

[![The globe and Hacker News on the live 0.7.0 Internets page](https://raw.githubusercontent.com/gary23w/meshtor/v0.7.0/docs/loom-web.png)](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/desktop.md#browse-onion-sites)

- **Desktop** — The Log out button beside the clock asks for confirmation. Hold Super and tap F9 twice for immediate logout. Save your work first. Window titles and themed icons distinguish apps, tools, documents and Garrett’s sign-in browser.
- **Studio and Workshop** — Open **Web → Internets → Studio** to customize a front page, create prints, change desktop colors and explore the collection. [Tour Studio](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/studio.md) · [Design stacks and build profiles](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/designs.md)
- **Private startup** — Choose **Private networks only** at boot. Enter an invitation or a supported onion address, or choose **Skip** to use the desktop without joining.
- **Web** — Back and Forward can restore eligible pages. Repeated Enter keeps the current connection attempt. Slow visits offer Stop and Skip images. The Tor gateway coordinates setup retries and gives browsing priority over background transfers. [Test conditions and limits](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/web-surfing.md)
- **Games and graphics** — Launch Meridian Rush, Vesper Patrol or Luanti’s offline Highlands world from Games. Rain, Meridian and Storm are available for graphics testing. The [VM launcher](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/build.md#trying-a-build) includes the EGL check and optional CPU placement controls. [Game controls](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/arcade.md)
- **Agent Garrett** — Press Super+G for the private, script-free sign-in window. Hosted requests stay offline if Tor drops. Private accounts need a paid plan for hosted AI. [Sign-in guide](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/desktop.md#open-agent-garrett)

### Verification and upgrades

The release image booted under BIOS and UEFI. We loaded Hacker News over Tor, opened both Garrett sign-in themes, launched all three games above and tested both logout paths. All 415 Python tests, 403 Rust tests and four offline browser suites passed. The signed Garrett 1.1.79 Linux package was checked separately. [Test details](https://github.com/gary23w/meshtor/blob/v0.7.0/docs/testing.md)

Use the new ISO to try 0.7.0. The live session is temporary. Back up your files and saved network keys before reinstalling. **Installation erases the selected disk.** The ISO is unsigned. Compare its SHA-256 with the value below and the checksum file.

```text
a31469bed9721d23101d9571ea049e49500eedac715664790204cd781f62a1a3  meshtor-os-0.7.0-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.7.0/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.7.0/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.7.0/SOURCE-SHA256SUMS).

- [Games and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.7.0/debian-arcade.tar) · [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.7.0/meshtor-desk-0.7.0-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.7.0/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.7.0/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.7.0/tools/meshtor-desk.LICENSE)
