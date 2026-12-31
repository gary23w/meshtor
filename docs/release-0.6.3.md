**[Download MeshTor OS 0.6.3 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.3/meshtor-os-0.6.3-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.3/SHA256SUMS) · [Installation guide](https://github.com/gary23w/meshtor/blob/v0.6.3/docs/installation.md)

### What changed

- **Desktop** starts in Peaceful. Open Settings to choose Agent Garrett for white on black or switch back to 0rcus. Change screen resolution and refresh rate with a 15-second rollback. Adjust graphics, sound output, volume and mute in the same place.
- **MeshTor Web** fills the window. Use the borderless **Page** button or press **F10** for permissions and optional page-size rounding. Copy and paste from the toolbar, text menus or keyboard. In Terminal use **Ctrl+Shift+C** and **Ctrl+Shift+V**.
- **Graphics and VMs** include the Rain benchmark, hardware detection, a software fallback and improved VM loading. The [VM helper](https://github.com/gary23w/meshtor/blob/v0.6.3/docs/build.md#trying-a-build) supports playback and optional manual clipboard transfers.
- **Global pages** can load signed content from several peers. For participating websites, you can get a verified asset pack or subscribe to updates for up to an hour. The site must approve the files. Providers can see requests. [Read about sharing and privacy](https://github.com/gary23w/meshtor/blob/v0.6.3/docs/site-images.md).

In a four-VM test, a 511 KB site pack took a median 2.49 seconds to prepare with two providers. A subscription adds traffic and is most useful for repeat visits. Ordinary web visits still use your own Tor connection. You can browse with zero peers. [Measured results](https://github.com/gary23w/meshtor/blob/v0.6.3/docs/benchmarks.md) vary by hardware, VM load and Tor route. Both one-minute graphics tests missed the 120 FPS pacing target.

### Before you install

Choose **Start MeshTor OS live** to try it without installing. The default joins Global. Choose **Private networks only** to skip Global. [Read the privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.3/docs/privacy.md).

**The installer erases the entire selected disk.** There is no in-place upgrade. Back up your files, saved keys and invitations before reinstalling. Run `status --version` to confirm the version after boot.

### Verification

The ISO is unsigned. Compare the SHA-256 with an independently trusted copy. The bundled Agent Garrett 1.1.79 files were checked against its signed Linux package. This release uses the official app build. Development-only Garrett renderer changes remain separate.

```text
6c4e34c06aa41e22027a810bda60acdbfe8e00fcc3166c0dbd8f48ec793d17eb  meshtor-os-0.6.3-amd64.iso
```

The release passed 379 Rust and 220 Python tests. Browser interaction checks passed at four sizes from 320 × 568 to 1280 × 800. The ISO booted under BIOS and UEFI in QEMU/KVM. The UEFI guest confirmed Tor traffic with zero peers, loaded a page across the full browser window and passed clipboard and Page menu checks. A fresh encrypted installation booted from disk, unlocked and accepted a separate login. The BIOS guest reported VirGL on an NVIDIA GeForce RTX 5070 and ran Rain alongside Web, Terminal and the bundled Garrett. [See the test results](https://github.com/gary23w/meshtor/blob/v0.6.3/docs/testing.md). Physical hardware installation remains untested.

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.3/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.3/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.3/SOURCE-SHA256SUMS).

- [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
