**[Download MeshTor OS 0.7.1 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.7.1/meshtor-os-0.7.1-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.7.1/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.1/meshtor-launcher-0.7.1.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/installation.md#first-boot)

### What changed

- Choose **Customize** in Start. Preview a palette, font, text size or spacing before applying it. Loom starts on a solid background. You can still pick a picture. Screen privacy hides task names and pauses VM clipboard sharing. [Loom guide](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/loom.md)
- **Chat and public listings** can take another route when a peer drops. Peers can catch up on recent posts and replies after reconnecting. Recovery has size and time limits. Closing the session discards the in-memory queue.
- In the MeshTor build of **Agent Garrett**, a focus event can now wake a sleeping background window. The animated background reuses glyph timing calculations. Meridian Storm overlaps weather calculations with graphics work on a virtual GPU. A new timing check measures bringing Garrett forward separately from typing. [Benchmark guide](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/graphics.md#meridian-storm)
- [Experimental TFC](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/tfc.md) adds two boot options for padded mesh links and two offline roles for file transfers. Padded links use up to 3 MB per minute per connected peer plus Tor overhead, even when idle. These modes disable external web access. Ordinary boot defaults stay the same. This feature has no independent security audit.
- On a regular boot with web access, open **Games** to review optional Steam setup through Debian. Steam and game downloads need additional storage. During testing over Tor, Valve rejected the first download. A verified local archive started the updater. Steam login and playing a Steam library title remain unverified. [Compatibility notes](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/loom.md#steam-for-linux)

### Verification and upgrades

The combined build passed 449 Python tests, 413 Rust tests and five browser checks. The two live recovery trials on the separate recovery image delivered 187 of 187 expected recipient updates. The combined release binaries also passed a two-peer TFC trial over Tor.

**Storm still misses a steady 120 FPS.** In two isolated 1 GiB runs with Garrett and three other apps open, 835 of 836 keystrokes produced a visible echo within 125 ms. The worst foreground frames were 53 and 44 ms. The worst frames while typing reached 68 and 242 ms. [Read the test results and limits](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/testing.md#release-071-checks).

The ISO contains the signed Agent Garrett 1.1.80 package and a separate MeshTor build of the desktop. The upstream signature covers the original package only. **The ISO is unsigned.** Verify the download against SHA256SUMS.

```text
012f46a3ecc99071f684d99a5c572bbc360f3007a44a3a10a49c33962b9bb17e  meshtor-os-0.7.1-amd64.iso
```

Try the live system before installing. Live changes disappear at shutdown. Back up your files, saved network keys and invitations to encrypted storage. **Installing erases the selected disk.** [Upgrade instructions](https://github.com/gary23w/meshtor/blob/v0.7.1/docs/installation.md#updating-a-system)

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.7.1/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.7.1/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.7.1/SOURCE-SHA256SUMS).

- [Games and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.7.1/debian-arcade.tar) · [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.80](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.80) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.7.1/meshtor-desk-0.7.1-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.7.1/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.7.1/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.7.1/tools/meshtor-desk.LICENSE)
