**[Download MeshTor OS 0.6.5 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.5/meshtor-os-0.6.5-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.5/SHA256SUMS) · [Installation guide](https://github.com/gary23w/meshtor/blob/v0.6.5/docs/installation.md)

### Onion library

A straight underline marks the selected category in MeshTor Web. Moving the pointer over another category leaves the underline in place. Keyboard focus remains visible.

This patch changes only the category styling and OS version in the [0.6.4 image](https://github.com/gary23w/meshtor/releases/tag/v0.6.4). Boot the new ISO to use the fix. Save your work before leaving a live session.

### Verification

We checked all six categories in three themes at four window widths and tested keyboard selection. We also booted the ISO in an offline QEMU VM and checked the All and News tabs in MeshTor Web. The installer and physical hardware were outside this test.

The ISO is unsigned. Compare its SHA-256 with an independently trusted copy.

```text
d18517ea080869517d5582746edda174e49a6e4ce0804b1171eb6195a8cb5ef4  meshtor-os-0.6.5-amd64.iso
```

### Source files

The tag includes the OS and MeshTor source. See [installed packages](https://github.com/gary23w/meshtor/releases/download/v0.6.5/packages.txt), [source map](https://github.com/gary23w/meshtor/releases/download/v0.6.5/sources.tsv) and [source hashes](https://github.com/gary23w/meshtor/releases/download/v0.6.5/SOURCE-SHA256SUMS).

- [Graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar) · [Desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar)
- [Browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar) · [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar)
- [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar) · [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) · [Fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar)
- [Agent Garrett 1.1.79](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79) · [Package list](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt) · [Signature](https://github.com/gary23w/agent-garrett/releases/download/v1.1.79/SHA256SUMS-packages-v1.1.79.txt.asc)
