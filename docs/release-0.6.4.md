**[Download MeshTor OS 0.6.4 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.4/meshtor-os-0.6.4-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.4/SHA256SUMS) · [Installation guide](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/installation.md)

### What changed

- **Chat** now has a searchable thread list, a people search and a directory of public Internets. Switch between Public chat, Threads and Internets with **Alt+1**, **Alt+2** and **Alt+3**. Drafts stay with each conversation while Chat is open. [Chat guide](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/networks.md#chat-and-private-networks)
- **Sharing** lets owners choose whether a signed public listing can travel one extra connection. Check the full owner ID before joining. Public names are optional and can be duplicated. [Privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/privacy.md)
- **MeshTor Web** has a plain Page button and supports F10 for the same menu. The mesh prepares spare Tor circuits and reduces repeated discovery requests. Website asset transfers use recent results to select providers. Ordinary site requests still use your own Tor connection.
- **Settings** now opens resolutions inside the page and reuses unchanged controls. The display trial still rolls back after 15 seconds. The VM desktop reuses its startup OpenGL check. If a later check is needed, Settings remembers the result even if you switch tabs.
- **Graphics** includes updated Rain frame pacing and optional per-frame measurements. The [VM guide](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/graphics.md) explains the separate host-side QEMU changes. Booting the ISO alone does not change the host emulator or the monitor refresh rate.

### Measured results

In a 1 GiB VM with four virtual CPUs, Rain averaged 119.5 FPS while typing. All 331 key changes appeared on time. Three runs that also tested Settings averaged 115.7–119.0 FPS and the longest frame took 263 ms. The software renderer averaged 120.0 FPS with background apps open and no typing. These are guest OpenGL swaps on the release candidate. The GPU did not sustain 120 FPS. [Frame times and input results](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/benchmarks.md)

Across the [live Tor trials](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/ordinary-first-live.md), all 48 ordinary visits loaded. The median HTTPS load fell from 9.58 to 7.34 seconds. The median wait for readable HTTPS text barely changed. The three-provider transfer improved from 2.71 to 2.34 seconds. One- and two-provider transfers took longer, and one relay needed a retry.

### Try it

Select **Start MeshTor OS live**. The default joins Global. To skip public discovery, choose **Private networks only**. Live sessions discard changes at shutdown. Run `status --version` to check which image booted.

**The installer erases the entire selected disk.** Back up files, invitations and keys before reinstalling. There is no in-place OS upgrade.

### Verification

381 Rust tests and 254 Python tests passed. We checked the browser at four sizes. The first candidate passed live boot, Tor and encrypted installation tests. The final ISO adds a small Settings fallback. We booted it in a 1 GiB VM with VirGL and saw MeshTor Web connect to Tor. A separate UEFI boot also passed. A separate three-VM test over live Tor used the Chat preview with controlled connections to check replies, listing discovery, signed updates and private invitations. [Test details](https://github.com/gary23w/meshtor/blob/v0.6.4/docs/testing.md#release-064-checks)

The ISO is unsigned. Compare this SHA-256 with an independently trusted copy. The bundled Agent Garrett files were checked against the signed 1.1.79 Linux package.

```text
b385145e740137da51676d9c3cdc970607018901f33df7f258c9c471dc2d82d9  meshtor-os-0.6.4-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.4/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.4/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.4/SOURCE-SHA256SUMS).

- [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
