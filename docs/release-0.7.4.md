**[Download MeshTor OS 0.7.4 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-os-0.7.4-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.7.4/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-launcher-0.7.4.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/installation.md#first-boot)

**Global can reconnect to recent peers after an Internet outage.** Private Chat also checks for a stale connection before showing a returning peer as available. Use 0.7.4 at both ends for the new behavior. Versions 0.7.2 through 0.7.4 share link v6.

### What changed

- **Global discovery.** After a confirmed route recovery, Global can try up to two recent direct neighbors alongside normal discovery. It passes only their addresses to the restarting service in an owner-only temporary file. The service removes that file on read and ignores hints older than 30 seconds or from another session. Offline and private-only boots skip this step. A returning neighbor can recognize your session. [Discovery and privacy](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/privacy.md#automatic-peer-discovery)
- **Private Chat.** If an invited host is slow to appear, one scheduled retry can use a fresh Tor isolation group. When a peer returns, the service waits for its old connection to clear before announcing the new link. This addresses a case where a message sent as soon as the peer appeared could get lost.
- **Files.** On a connection with long delays and spare capacity, updated peers can gradually increase from four to eight outstanding 96 KiB requests. The reader backs off if the transfer slows. Keep both private Chat windows open and the source file unchanged to allow recovery. [File transfer guide](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/tfc.md#transfer-a-file)

Standard remains the default. [TFC](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/tfc.md) keeps its existing cover schedule. These changes do not switch on faster cover or add periodic traffic to established idle links. Graphics defaults are unchanged.

### Verification and limits

The release ISO booted under BIOS and UEFI. In two live Tor tests we disconnected the receiver during a transfer for 29 seconds, then reversed direction and disconnected the other receiver for 26 seconds. Both files resumed automatically, matched the sender’s SHA-256 and left no partial copy. Both first messages and their replies arrived. All 432 Rust tests and 531 packaged Python tests passed. [Release tests](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/testing.md#release-074-checks)

Measured throughput rose from about 531 to 883 KiB/s in a controlled test with a 600 ms delay per request. A separate live Tor trial used four requests throughout and showed no consistent gain. Reconnection times depend on the available peers and Tor circuits. [Measurements and limitations](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/testing.md#peer-discovery-and-files-checks-for-074)

[Web](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/desktop.md#privacy-in-web) starts with scripts off and blocks website file downloads. Press **F10** to check permissions. WebKit still processes untrusted content, and websites can identify you. MeshTor Web has a different fingerprint from Tor Browser. These controls cannot guarantee protection from browser flaws. The peer protection design has no independent security audit.

The signed Agent Garrett 1.1.80 package and the separate MeshTor desktop build are included. **The ISO is unsigned.** Check the downloaded image against SHA256SUMS.

```text
5fd01aed20bb130b8b1c509b3e98257c7a9bad9bfe0944c3d9ff9f96e3784553  meshtor-os-0.7.4-amd64.iso
```

Try the live system before installing. Save your files, keys and invitations to encrypted storage first. **Installing erases the selected disk.** [Upgrade instructions](https://github.com/gary23w/meshtor/blob/v0.7.4/docs/installation.md#updating-a-system)

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.7.4/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.7.4/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.7.4/SOURCE-SHA256SUMS).

- [Games and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.7.4/debian-arcade.tar) · [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.80](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.80) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-desk-0.7.4-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.7.4/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.7.4/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.7.4/tools/meshtor-desk.LICENSE)
