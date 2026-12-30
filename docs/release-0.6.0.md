**[Download MeshTor OS 0.6.0 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.6.0/meshtor-os-0.6.0-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.0/SHA256SUMS) · [Setup and privacy guide](https://github.com/gary23w/meshtor/blob/v0.6.0/README.md)

The Debian 13 image runs as a live desktop or installs to an encrypted disk. The ISO is 1,088,464,896 bytes. Its SHA-256 is

```text
fb594001fa4d8105e5ff2db6ce7e8d57378c73abdb90931a20b40bd5c60b538d  meshtor-os-0.6.0-amd64.iso
```

### What’s new

- **MeshTor Web** opens up to six tabs. The browser starts setting up the requested HTTPS connection while the page engine starts. Use **Ctrl+L** for an address, **Ctrl+I** to switch images on or off, and **F10** for page permissions. Searches require confirmation and use DuckDuckGo Lite on its onion service.
- **The desktop** reuses common screens and loads app search results in small batches. Choose **Settings → Graphics** to see whether the session detected hardware acceleration. Press **Super+Space** and open **Shortcuts** for the keyboard guide.
- **Installed accounts** have separate home directories and settings. Use **Settings → Accounts** to add users. The live session signs in automatically as `user`. Its public password is `meshtor`. Choose **Owner session** at boot for temporary administration. An encrypted installation uses passwords you choose.
- **Private Internets** can distribute signed text, static sites and file collections through willing peers. A signature identifies the publisher. Review files before opening them. Ordinary websites still go through the local Tor gateway and work with zero peers.
- **Agent Garrett 1.1.78** includes optional desktop, dedicated browser and Neovim controls. These integrations are off by default. The app also has tools with your Linux user's permissions. A hosted login identifies you to Garrett. Hosted chat sends prompts and tool results to the service and may use credits.

### Before you upgrade

**Live users** should save work to encrypted storage before shutdown. Download the ISO and SHA256SUMS, verify the checksum, and boot fresh media. Keep your previous media until you have tested the new system. The final Edge test image and this release have identical bytes.

**Installed users** should make and verify an encrypted backup of files, settings, invitations and private network keys. Try the live image on your hardware first. There is no in-place OS upgrade. Debian package updates alone cannot install this release. **The installer erases the entire selected disk.** Read the [installation guide](https://github.com/gary23w/meshtor/blob/v0.6.0/README.md#encrypted-installation) before proceeding.

### Privacy and test results

**Browser defaults changed.** Regular tabs allow images, JavaScript, user-initiated media and third-party HTTPS resources. This increases exposure to tracking. Use **F10 → Text only** or turn off JavaScript before visiting a site. MeshTor Web has different fingerprinting protections from Tor Browser. [Tor Project guidance](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/)

Standard boot joins Global and keeps discovery running when you switch Internets. Select **Private networks only** at boot to avoid Global. In **Offline peers on a local network** mode, local peers see your LAN address. The ISO is unsigned and has no independent security audit. The checksum helps detect download changes. It cannot authenticate the publisher by itself.

In the main six-VM live Tor run, all 36 visits produced readable content. All 12 HTTPS visits and 19 of 24 onion visits finished loading. Five visits to the Debian onion mirror remained incomplete. Some separate tests timed out or failed to find peers. Garrett's email form rendered over Tor in two guests. Hosted sign-in through code entry and token exchange remains unverified. A provider may refuse a Tor connection. [Measurements, bandwidth and limitations](https://github.com/gary23w/meshtor/blob/v0.6.0/docs/edge-preview.md)

### Source files

Only the ISO is needed to boot. [Packages](https://github.com/gary23w/meshtor/releases/download/v0.6.0/packages.txt) and [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.0/sources.tsv) list the installed versions and corresponding source files. [Source checksums](https://github.com/gary23w/meshtor/releases/download/v0.6.0/SOURCE-SHA256SUMS) cover the manifests and archives. GitHub’s source archives contain the OS and MeshTor code.

The matching Debian sources span [desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.0/debian-desktop.tar), [browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar), [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar), [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) and [fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar). The unchanged [Linux Rust dependencies](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar) are available with the earlier release. The [Agent Garrett Linux package](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.78) is pinned by hash in [install-garrett.sh](https://github.com/gary23w/meshtor/blob/v0.6.0/install-garrett.sh).
