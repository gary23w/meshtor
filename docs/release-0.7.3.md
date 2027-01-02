**[Download MeshTor OS 0.7.3 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.7.3/meshtor-os-0.7.3-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.7.3/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.3/meshtor-launcher-0.7.3.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/installation.md#first-boot)

**Use 0.7.3 on both machines for the new Files and Chat features.** Peers running 0.7.2 can still join and transfer files using the earlier schedule. Both versions use link v6. Upgrade older peers and relays together.

### What changed

- **Global** waits for a failed lookup before volunteering for an introduction address. If the first connection stalls, a peer can try calling back. You can still browse with zero neighbors when Tor is ready. [How discovery works](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/privacy.md#automatic-peer-discovery)
- **Private Chat and Files** can rejoin a room and continue a download after an Internet outage. Keep both Chat windows open and leave the source file unchanged. The receiver checks the returning peer, the offer and the file hash. Closing either window or rebooting ends automatic recovery. Reconnecting through Tor can take several minutes. [Transfer a file](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/tfc.md#transfer-a-file)
- **File transfers** can request up to four 96 KiB parts at once. Standard stays the default. TFC cover traffic and consent for faster transfers work as before. [Modes and bandwidth](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/tfc.md)
- **The live console** keeps the prompt and last line visible after scrolling. On supported VirtIO displays the console and desktop use matching timings to keep the screen visible when switching between the desktop and a text terminal. [Console checks](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/testing.md#live-console-check)
- **Games** can launch the original DOOM and DOOM II levels from your own Steam installation. The first launch offers Crispy Doom and its dependencies from Debian’s signed catalog if needed. The image contains no commercial game data. [Setup and limits](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/loom.md#play-the-original-doom-levels)

### Verification and limits

The release ISO booted in BIOS and UEFI guests with and without VirGL. Both accelerated guests completed ten desktop and console round trips each. On live Tor, two guests resumed private transfers after separate 200-second and 26-second outages. Both file hashes matched. The combined build passed 526 Python tests, 428 Rust tests and five offline interface suites. Steam sign-in and gameplay were outside this release test. [Results and test conditions](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/testing.md#release-073-checks)

On one live Tor connection, two 4 MiB transfers averaged 18.87 seconds with the new schedule and 20.36 seconds with the earlier one. The 1 MiB results varied. The three-client Global test connected everyone 35 seconds after the last Tor startup. In an earlier trial, the last client waited 164 seconds for its first neighbor. Neither speed nor connection time is guaranteed.

[Web](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/desktop.md#privacy-in-web) starts with scripts off and blocks website file downloads. Press **F10** to check permissions. WebKit still processes untrusted content, and websites can identify you. MeshTor Web has a different fingerprint from Tor Browser. These controls cannot guarantee protection from browser flaws. The peer protection design has no independent security audit.

The signed Agent Garrett 1.1.80 package and the separate MeshTor desktop build are included. **The ISO is unsigned.** Check the downloaded image against SHA256SUMS.

```text
2f5533a1113704e380fa15034535c1ba4d8aacec05b2e0c723e4ced47ae52c9e  meshtor-os-0.7.3-amd64.iso
```

Try the live system before installing. Save your files, keys and invitations to encrypted storage first. **Installing erases the selected disk.** [Upgrade instructions](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/installation.md#updating-a-system)

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.7.3/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.7.3/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.7.3/SOURCE-SHA256SUMS).

- [Games and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.7.3/debian-arcade.tar) · [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.80](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.80) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.80/SHA256SUMS-packages-v1.1.80.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.7.3/meshtor-desk-0.7.3-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.7.3/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.7.3/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.7.3/tools/meshtor-desk.LICENSE)
