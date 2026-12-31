**[Download MeshTor OS 0.6.6 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.6/meshtor-os-0.6.6-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.6/SHA256SUMS) · [Installation guide](https://github.com/gary23w/meshtor/blob/v0.6.6/docs/installation.md)

### Peer-to-peer Internets, Mail and Loom

Open **Web → Create Internet** to host a signed front page with private `.mesh` names. Share an invitation with friends or list it on Global. The [new introduction](https://github.com/gary23w/meshtor/blob/v0.6.6/README.md#how-the-peers-meet) shows how peers meet through Tor, why there is no router setup, and how each computer limits its number of direct connections.

![MeshTor OS 0.6.6 Home in violet and mint Loom](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.6/docs/loom-home.png)

- **Mail** opens from the envelope on the taskbar, **Ctrl+M** in Home or `mail` in Terminal. Create a temporary Guerrilla Mail inbox without a key or use Temp-Mail.io with a key. Both receive only. For sending and receiving, create an AgentMail inbox with your own API key or connect Gmail with an OAuth access token. Mail uses the selected Internet’s Tor gateway. Providers may keep messages. Keep account recovery and private mail out of disposable inboxes. [Mail guide](https://github.com/gary23w/meshtor/blob/v0.6.6/docs/desktop.md#mail)
- **Web** adds BBC News, Ahmia and the SecureDrop newsroom directory to the onion library and new-tab shortcuts. The local catalog now has 22 destinations. **Publish a page** and **Share site assets** open while Tor connects. Drafts wait for Global and your confirmation.
- **Loom** now pairs violet window frames and lavender icons with mint highlights. The maximize and restore controls have larger targets. Taskbar labels sit beside their icons on the left. [Take the illustrated tour](https://github.com/gary23w/meshtor/blob/v0.6.6/docs/desktop.md)
- **Virtual machines** keep a copy of Home for faster redraws in automatic mode on accelerated VirtIO. Web renders its local dashboard in software on VirtIO so it competes less with other apps for GPU time. Websites can still use GPU compositing. The launcher default remains 2 GiB per guest. [Display, graphics and sound](https://github.com/gary23w/meshtor/blob/v0.6.6/docs/graphics-settings.md)

Boot the new ISO to try the changes. Live sessions discard changes at shutdown. Back up an installed system before reinstalling. **The installer erases the selected disk.** [Update instructions](https://github.com/gary23w/meshtor/blob/v0.6.6/docs/installation.md#updating-a-system)

### Verification

The rebuilt ISO booted to Home in BIOS and UEFI virtual machines. All 290 Python tests passed, along with site pack checks and browser interactions at four viewport widths. Separate Tor checks reached all three new onion services and read a Guerrilla Mail welcome message. We used simulated accounts for two-way mail tests. We did not send external email or verify delivery through a live account. [Test report](https://github.com/gary23w/meshtor/blob/v0.6.6/docs/testing.md#release-066-checks)

The ISO is unsigned. Compare its SHA-256 with an independently trusted copy.

```text
05bde0d2967c943468c3abc85412710864c9fc519c134ee0b116494d4568f216  meshtor-os-0.6.6-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.6/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.6/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.6/SOURCE-SHA256SUMS).

- [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.6/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
