![MeshTor OS](docs/meshtor-banner.png)

# <img src="docs/meshtor.png" width="48" height="48" align="absmiddle" alt=""> MeshTor OS

A Linux desktop for browsing through Tor, chatting and sharing files. No account required.

**[Download MeshTor OS 0.6.5 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.5/meshtor-os-0.6.5-amd64.iso)** · [Verify the download](docs/installation.md#verify-the-download) · [Release notes](https://github.com/gary23w/meshtor/releases/tag/v0.6.5)

[![Home with Web, Chat, Games, Friends, Files and Tools](docs/loom-home.png)](docs/desktop.md)

**[Tour the desktop](docs/desktop.md)** · [Explore the onion library](docs/loom-web.png) · [Start a private room](docs/networks.md#create-a-private-room-for-friends-or-family) · [Build the ISO](docs/build.md)

## Try it without installing

1. Mount the ISO as a virtual DVD in a VM, or write it as a disk image to a spare USB drive. **Writing the USB erases it.** The [VM launchers](docs/build.md#trying-a-build) default to 2 GiB of RAM.
2. Boot from the DVD or USB. The default **Start MeshTor OS live - Automatic global mesh** joins Global. Choose **Private networks only** to skip it.
3. Connect to Wi-Fi or Ethernet. When Home shows **TOR READY**, open **Web**. You can browse with zero peers.

Live sessions discard changes at shutdown. Public chat can reach people beyond your direct peers. [Privacy and network modes](docs/privacy.md)

## Install on an encrypted disk

**The installer erases the entire selected disk.** Back up your files first. Allow at least 12 GiB of disk space. We recommend a 24 GiB disk and 4 GiB of RAM.

Boot the ISO, choose **Install MeshTor OS - Encrypted disk** and [follow the installation steps](docs/installation.md#encrypted-installation). Keep your disk passphrase safe. There is no recovery key.

## Benchmarks

We ran the 0.6.5 ISO in a 1 GiB VM with four virtual CPUs, Web, Mousepad, Garrett and Terminal open. Both graphics modes displayed every test keystroke on time. Both fell short of a steady 120 FPS.

| Test | Result |
| --- | --- |
| GPU · VirGL on RTX 5070 | 119.6 guest FPS in both runs. The VM window showed 118.1 and 118.4 updates/s while typing. Longest frame 34.9 ms. |
| CPU · VirtIO 2D with Mesa | 120.0 guest FPS. The window showed 63.5 updates/s while typing. Longest frame 12.7 ms. |
| Web over Tor · [0.6.5 development test](docs/route-performance.md) | 21 of 24 visits finished on each route. Median time to readable text was 2.01 s on HTTPS and 5.77 s on onion sites. |
| P2P · [401 KB transfer in an earlier trial](docs/ordinary-first-live.md) | Median transfer took 3.20 s with one provider, 2.83 s with two and 2.34 s with three. |

[Benchmark details](docs/benchmarks.md) · [All guides](docs/README.md) · [Report a problem](https://github.com/gary23w/meshtor/issues/new) · [Updates](docs/installation.md#updating-a-system) · [License](LICENSE)
