**[Download MeshTor OS 0.6.9 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.6.9/meshtor-os-0.6.9-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.6.9/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.6.9/meshtor-launcher-0.6.9.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.6.9/docs/installation.md#first-boot)

### Connect Agent Garrett over Tor

Press **Super+G** to open **Tool selection**, choose **Open Garrett**, then **Sign in with Agent Garrett**. The taskbar shows three distinct windows. Use the sliders for **Tool selection**, the **Agent Garrett** silhouette to return to chat and the **Web · Garrett** globe to sign in.

The private sign-in window works with page JavaScript off. Enter your sign-in key, check the workspace and choose **Connect**. Your web dashboard stays closed on detected Tor connections.

[![Agent Garrett private sign-in on the Loom desktop](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.9/docs/garrett-private-dark.png)](https://github.com/gary23w/meshtor/blob/v0.6.9/docs/desktop.md#open-agent-garrett)

- **Existing customers** can create desktop keys from **Plan & settings** in their regular dashboard outside Tor. Use the key for your existing workspace to keep your plan.
- **New customers** can create sign-in and recovery keys without an email address. Save them separately before shutting down a live session. Hosted use requires a paid plan. Open the Stripe payment link separately or scan the QR code with your phone. That device sends its own connection and billing details to Stripe.
- **Local mode** still works with your own model. Desktop control and editing remain optional.

### What happens if Tor drops

The launcher checks the MeshTor firewall before opening Garrett. The firewall blocks direct Internet traffic from desktop apps, including tools that ignore proxy settings. Hosted requests may fail or wait for Tor to reconnect. A waiting message can resume automatically. [Privacy and network limits](https://github.com/gary23w/meshtor/blob/v0.6.9/docs/privacy.md#agent-garrett-in-meshtor-os)

### Verification and upgrades

All 326 automated tests passed. We booted the ISO under BIOS and UEFI and checked the three taskbar labels with the live Garrett sign-in form open in light and dark themes. We tested paid access and recovery after a Tor interruption with an isolated account and simulated chat replies. [Test details](https://github.com/gary23w/meshtor/blob/v0.6.9/docs/testing.md#release-069-checks)

This release changes MeshTor OS. It keeps the signed Agent Garrett 1.1.79 package and the separate MeshTor desk. The OS image is unsigned. [Use new boot media](https://github.com/gary23w/meshtor/blob/v0.6.9/docs/installation.md#verify-the-download) to get the changes. Back up your files before reinstalling.

```text
d2097ea8c65e59d8d1876cbed2a04eb7aad79e093c39704bb8fd330086699587  meshtor-os-0.6.9-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.9/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.9/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.9/SOURCE-SHA256SUMS).

- [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.6.9/meshtor-desk-0.6.9-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.6.9/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.6.9/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.6.9/tools/meshtor-desk.LICENSE)
