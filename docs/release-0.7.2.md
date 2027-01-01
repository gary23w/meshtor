**[Download MeshTor OS 0.7.2 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.7.2/meshtor-os-0.7.2-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.7.2/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.2/meshtor-launcher-0.7.2.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/installation.md#first-boot)

**Upgrade peers and relays together.** MeshTor OS 0.7.2 uses link v6. Earlier versions cannot establish a peer connection with this release. You can still browse the web on Global with zero peers once Tor is ready.

### What changed

- **Web starts with scripts off.** Press **F10** to review permissions for the current site. Web blocks website downloads, including clicked download links, and denies file pickers, print requests and script dialogs. Some sites will lose functionality. Updating Agent Garrett requires confirmation in the browser toolbar. [Web permissions](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/desktop.md#privacy-in-web)
- **Standard is the default on a fresh boot.** Peer traffic uses encrypted, padded records. Once Tor is ready, open **Settings → Config → TFC mode** to send cover traffic on a schedule. Both peers need to enable it for cover in both directions. Steady cover on both ends uses about 44.82 MB per hour per link before overhead, even when idle. This applies to peer links. Websites still receive ordinary web requests through Tor. [TFC controls and limits](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/tfc.md)
- **Private rooms** can share files up to 1 GiB each and retry missing blocks. Keep the room open and the source file unchanged. The receiver verifies the bytes before saving and preserves existing files. [File transfers](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/tfc.md#transfer-a-file)
- **Mail** adds a shortcut to Proton Mail’s onion site in Web. The taskbar puts Garrett next to Mail across all three desktop profiles. [Desktop guide](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/desktop.md#mail)
- **Steam** checks the firewall service and uses the desktop proxy settings. Setup can retry the exact client archive from Valve’s stable channel. Debian checks the expected hash. The optional [gaming launcher](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/game-vm.md) checks hardware acceleration and lets you select a GPU vendor. Meridian Storm batches more wind calculations and measures time spent drawing the screen. [Steam setup and limits](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/loom.md#steam-for-linux)

### Verification and upgrades

The ISO booted in diskless BIOS and UEFI guests. The combined build passed 496 Python tests, 418 Rust tests and five offline browser suites. Two temporary peers on live Tor switched between Standard and TFC, recovered a 1 MiB transfer after a missing block and continued chatting. [Test results and limits](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/testing.md#release-072-checks)

MeshTor Web uses WebKitGTK and has a different fingerprint from Tor Browser. WebKit still processes untrusted pages and images. These changes cannot guarantee protection from browser flaws or prevent identification by a website. The TFC integration has no independent security audit. Steam sign-in, gameplay and frame rates depend on your hardware, the game and the network. [Privacy guide](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/privacy.md)

The ISO contains the signed Agent Garrett 1.1.80 package and a separate MeshTor build of the desktop. The upstream signature covers the original package only. **The ISO is unsigned.** Verify the download against SHA256SUMS.

```text
917ee825208ecdb13e8202ed091f1aa00779641c76f97d1354de0e4fc3e6c6d2  meshtor-os-0.7.2-amd64.iso
```

Try the live system before installing. Live changes disappear at shutdown. Back up your files, saved network keys and invitations to encrypted storage. **Installing erases the selected disk.** [Upgrade instructions](https://github.com/gary23w/meshtor/blob/v0.7.2/docs/installation.md#updating-a-system)

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.7.2/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.7.2/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.7.2/SOURCE-SHA256SUMS).

- [Games and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.7.2/debian-arcade.tar) · [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.80](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.80) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.7.2/meshtor-desk-0.7.2-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.7.2/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.7.2/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.7.2/tools/meshtor-desk.LICENSE)
