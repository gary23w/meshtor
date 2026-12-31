**[Download MeshTor OS 0.6.5 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.5/meshtor-os-0.6.5-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.5/SHA256SUMS) · [Installation guide](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/installation.md)

### Video, Chat and the desktop

- **Web** plays H.264 and AAC in MP4, including fragmented MP4 through Media Source Extensions. Press Play to start. Check **Page → JavaScript and media** if playback is disabled. The selected onion library tab keeps its underline as you move across other tabs.
- **Public Chat** posts and replies can travel through multiple Global peers. Public Internet listings can reach people beyond your direct connections. Relaying is bounded and delivery is best effort. Keep private details and room codes out of public posts.
- **Private rooms** still use invitations. Check the owner ID before joining an Internet. A public listing can spread after the owner stops announcing it.
- **Loom** opens by default with a new fedora icon and a single taskbar. Choose **Settings → Desktop theme → Agent Garrett** for white on black or **0rcus** for amber.
- **Global and Web** can try another connection sooner when a first attempt stalls. Participating sites can offer matching files for their HTTPS and onion addresses. Ordinary visits still fetch the page through Tor.
- **VM launchers** now assign 2 GiB per guest by default. To request 1 GiB, use `--memory-mib 1024` with the Linux helper or `-MemoryMiB 1024` with `-Iso` in PowerShell. Accelerated VirtIO sessions batch GTK drawing. The WSL launcher releases cached parts of its temporary CD copy during verification.

Boot the new ISO to try the changes. Save your work before closing a live session. See the [desktop guide](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/desktop.md), [network guide](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/networks.md) and [update instructions](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/installation.md#updating-a-system).

### Test results

The ISO booted in BIOS and UEFI. We installed to an encrypted virtual disk, removed the ISO, unlocked the disk and signed in. Three 896 MiB guests using the release image passed live Tor checks for public posts, replies, discovery, signed pages and private rooms. The [test report](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/testing.md#three-guests-on-the-release-image) explains how we isolated second-hop delivery.

The booted ISO played all three test videos in sandboxed WebKit. In a 1 GiB VM with four virtual CPUs, all 757 test keystrokes appeared before the next keystroke. VirGL averaged 119.6 guest FPS in two one-minute trials. The slowest rolling seconds had 96 and 97 frames. VirtIO 2D averaged 120.0 in the guest and about 63 visible updates per second while typing. **Neither mode delivered a constant 120 FPS.**

In a [separate live Tor comparison](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/route-performance.md), completed onion visits rose from 17 to 21 of 24 and completed HTTPS visits fell from 24 to 21 of 24. Median time to readable text increased on both routes. The test used a development build and included a host interruption before the final round.

See the [test report](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/testing.md) and [benchmarks](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/benchmarks.md).

The ISO is unsigned. Compare its SHA-256 with an independently trusted copy.

```text
5c8a2b047bc51d47cced40a2c7e460f26882c0a8abc14b243b7bd1f4485130ec  meshtor-os-0.6.5-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.5/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.5/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.5/SOURCE-SHA256SUMS).

- [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.5/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
