**[Download MeshTor OS 0.6.1 for x86-64 PCs](https://github.com/gary23w/meshtor/releases/download/v0.6.1/meshtor-os-0.6.1-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.1/SHA256SUMS) · [Setup and privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.1/README.md)

MeshTor OS 0.6.1 includes one-click updates for Agent Garrett in both live sessions and encrypted installations. The Debian 13 image is 1,088,464,896 bytes. Its SHA-256 is

```text
66dd0e282836d4b5b4fb407acd3b7094cf63d47b3f0d30df57ecacfc6ece4c6b  meshtor-os-0.6.1-amd64.iso
```

### Upgrade Agent Garrett

Open [Agent Garrett downloads](https://gary23w.github.io/agent-garrett/) in a regular **MeshTor Web** tab with web access enabled. Click **Upgrade Garrett on MeshTor OS** and wait for **Done**. No terminal, setup package or administrator password is needed on this image.

The updater uses Tor to check Garrett’s signed Linux repository, verifies the package and tests the new executable before switching versions. If Garrett is already running, finish your work and reopen it. The update applies to your Linux account and keeps your profile. In live mode, it lasts until shutdown.

**Create account** and **Sign in with Agent Garrett** now open Garrett’s standard login page. Hosted sign-in identifies you to the service. Desktop control, browser control and editor access remain optional.

### Already using MeshTor OS 0.6.0?

Owners of an original encrypted 0.6.0 installation can [enable one-click Garrett updates once](https://gary23w.github.io/agent-garrett/meshtor.html#setup) without reinstalling. Live users can boot this image from fresh media after saving their work. To change the OS itself, read the [installation guide](https://github.com/gary23w/meshtor/blob/v0.6.1/README.md#encrypted-installation) and verify your backups first. **The installer erases the selected disk.**

### Verification and limitations

All 128 local Python tests passed. The image includes Agent Garrett 1.1.78. In a fresh virtual machine over Tor, the top button upgraded it to 1.1.79. Both the running desktop app and the command-line launcher used 1.1.79. The button in the MeshTor OS section then reported that Garrett was current. Both standard login pages loaded. Testing stopped before credentials or verification codes were entered.

The ISO is unsigned. A matching checksum detects a changed download, but a checksum obtained with the image cannot authenticate its publisher. The default boot joins Global. See the [privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.1/README.md) before using the system. Testing covered a virtual machine. Physical hardware and a new encrypted installation remain untested for this release.

### Source files

GitHub’s source archives contain the OS and MeshTor code. The [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.1/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.1/sources.tsv) and [source checksums](https://github.com/gary23w/meshtor/releases/download/v0.6.1/SOURCE-SHA256SUMS) match 0.6.0. This release includes the desktop archive. The links below also point to the matching archives shared with earlier releases.

- [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.1/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) and [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar), [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) and [fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.78](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.78), pinned in [install-garrett.sh](https://github.com/gary23w/meshtor/blob/v0.6.1/install-garrett.sh)
