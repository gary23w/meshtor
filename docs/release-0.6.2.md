**[Download MeshTor OS 0.6.2 for x86-64 PCs](https://github.com/gary23w/meshtor/releases/download/v0.6.2/meshtor-os-0.6.2-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.2/SHA256SUMS) · [Setup and privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.2/README.md)

**Agent Garrett 1.1.79 is ready on the first boot.** MeshTor OS 0.6.2 includes the latest stable Garrett release available at publication. It works in live sessions and on encrypted installations. The Debian 13 ISO is 1,088,464,896 bytes.

```text
05e94fa28093bbf921e6fc3c2242358045320321b53b00150549c8e37bf72018  meshtor-os-0.6.2-amd64.iso
```

### Future Garrett upgrades

Open [Agent Garrett downloads](https://gary23w.github.io/agent-garrett/) in a regular MeshTor Web tab with web access enabled. Click **Upgrade Garrett on MeshTor OS** and wait for **Done**. The updater checks the signed Linux repository over Tor and verifies the app before switching versions. If Garrett is already open, finish your work and reopen it. Your profile stays in place. Live session changes last until shutdown.

**Already using 0.6.1?** Use the same button to get 1.1.79 without reinstalling MeshTor OS. On encrypted 0.6.0 installations, the owner can [enable the updater once](https://gary23w.github.io/agent-garrett/meshtor.html#setup). For a newer live image, save your work and boot fresh media. Review the [installation guide](https://github.com/gary23w/meshtor/blob/v0.6.2/README.md#encrypted-installation) before changing an installed OS. **The installer erases the selected disk.**

### Build and verification

This release updates the bundled Garrett in the verified 0.6.1 image. New builds automatically select the latest stable release, verify its signed package checksums and compare the finished image with the verified files. The release tool checks again before publication.

All 138 Python tests passed. A fresh live VM launched the bundled 1.1.79 before any upgrade. The first click on the public download page over Tor reported that 1.1.79 was already up to date. The build check rejected the older 0.6.1 image and an invalid local archive.

The ISO is unsigned. A matching checksum detects a changed download but cannot authenticate the publisher by itself. The default boot joins Global. See the [privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.2/README.md) before use. Physical hardware and a fresh encrypted installation remain untested for this release.

### Source files

GitHub’s source archives contain the OS and MeshTor code. The [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.2/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.2/sources.tsv) and [source checksums](https://github.com/gary23w/meshtor/releases/download/v0.6.2/SOURCE-SHA256SUMS) match 0.6.0. This release includes the desktop archive. The links below also point to the matching archives shared with earlier releases.

- [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) and [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar), [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) and [fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) for Linux x86-64, verified against the [signed package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) and its [signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc).
