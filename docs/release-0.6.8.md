**[Download MeshTor OS 0.6.8 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.6.8/meshtor-os-0.6.8-amd64.iso)** · [Verify the ISO](https://github.com/gary23w/meshtor/releases/download/v0.6.8/SHA256SUMS) · [VM launcher](https://github.com/gary23w/meshtor/releases/download/v0.6.8/meshtor-launcher-0.6.8.zip) · [First boot](https://github.com/gary23w/meshtor/blob/v0.6.8/docs/installation.md#first-boot)

Click the hat in the bottom left. You can see whether Tor is ready, how many peers are connected and which apps you can open. Agent Garrett is the first thing on the menu. Press **Super+G** to open it directly from whatever you’re working on.

[![Loom Start panel on a running 0.6.8 desktop with Tor ready and one peer](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/loom-start.png)](https://github.com/gary23w/meshtor/blob/v0.6.8/docs/desktop.md)

### Start stays out of your way

The desktop opens to your wallpaper. **Super+Space** or the hat toggles Start above the taskbar. Press **Ctrl+K** to find an app, or hit **Esc** to get back to your work. Start closes when you launch an app or click outside it.

### Garrett follows your desktop

The new icon drops the white outline. Garrett’s dashboard, chat and settings pick up Loom’s violet and mint, and the taskbar stays visible. Try **Start → Settings** with Garrett open. The same dashboard is shown below in all three themes, captured in a live VM running this ISO.

[![The Agent Garrett dashboard in Loom](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/loom-dashboard.png)](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/loom-dashboard.png)

| Agent Garrett | 0rcus |
| --- | --- |
| [![Monochrome desktop and Garrett dashboard](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/garrett-theme.png)](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/garrett-theme.png) | [![Amber desktop and Garrett dashboard](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/orcus-theme.png)](https://raw.githubusercontent.com/gary23w/meshtor/v0.6.8/docs/orcus-theme.png) |

Choose **Local mode** to bring your own model, or open Garrett for hosted chat. [Desktop and browser control](https://github.com/gary23w/meshtor/blob/v0.6.8/docs/desktop.md#open-agent-garrett) are off until you allow them for the session. Editing in Neovim has its own permission.

### Your live password lasts one boot

Before the desktop opens, type a private password twice at the console. Use 12 to 128 printable ASCII characters on the US layout. Typing is hidden. The live user gets full **sudo** access with that password, and each command asks again. Shutdown clears the live password. Installed owners continue to use their login password.

### Sign-in over Tor

Web and the account window can now load the temporary frames used by interactive verification. Web now uses the same dedicated sign-in route as the Garrett account window, with automatic route switching disabled during the exchange. If a provider declines a request, the window distinguishes the refusal from a check you can complete. A provider may still refuse a Tor connection.

### Verification

We booted this ISO in BIOS and UEFI VMs, ran 319 desktop and system tests, and checked both VM launchers. Garrett’s hosted form loaded over Tor. We tested editing keys and returning to the app with local test pages. We did not complete a hosted CAPTCHA, registration or sign-in. [Test details](https://github.com/gary23w/meshtor/blob/v0.6.8/docs/testing.md#release-068-checks)

```text
95f1efe2820746d044c0dae09850559989745d08700d68221d205380ae5a29a0  meshtor-os-0.6.8-amd64.iso
```

The ISO is unsigned. The original signed Garrett 1.1.79 package is intact. MeshTor supplies the themed desk separately and checks its SHA-256. [Build and verification instructions](https://github.com/gary23w/meshtor/blob/v0.6.8/docs/build.md#checking-garrett-before-release)

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.8/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.8/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.8/SOURCE-SHA256SUMS).

- [Media additions](https://github.com/gary23w/meshtor/releases/download/v0.6.8/debian-media.tar) · [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
- [MeshTor desk](https://github.com/gary23w/meshtor/releases/download/v0.6.8/meshtor-desk-0.6.8-amd64.gz) · [Source patch](https://github.com/gary23w/meshtor/blob/v0.6.8/tools/meshtor-desk.patch) · [Build script](https://github.com/gary23w/meshtor/blob/v0.6.8/tools/build_desk.sh) · [License](https://github.com/gary23w/meshtor/blob/v0.6.8/tools/meshtor-desk.LICENSE)
