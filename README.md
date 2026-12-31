# MeshTor OS

A Linux desktop for browsing through Tor, chatting and sharing files. No account required.

**[Download MeshTor OS 0.6.4 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.4/meshtor-os-0.6.4-amd64.iso)** · [Verify the download](docs/installation.md#verify-the-download) · [Release notes](https://github.com/gary23w/meshtor/releases/tag/v0.6.4)

## Try it without installing

1. Mount the ISO as a virtual DVD in a VM, or write it as a disk image to a spare USB drive. **Writing the USB erases it.**
2. Boot from the DVD or USB. The default **Start MeshTor OS live - Automatic global mesh** joins Global. Choose **Private networks only** to skip it.
3. Connect to Wi-Fi or Ethernet. When you see **Tor connected**, open **Internets** to browse. No peers needed.

Live sessions discard changes at shutdown. Public chat is open to everyone. [Privacy and network modes](docs/privacy.md)

## Encrypted installation

**The installer erases the entire selected disk.** Back up your files first. Allow at least 12 GiB of disk space. We recommend a 24 GiB disk and 4 GiB of RAM.

Boot the ISO, choose **Install MeshTor OS - Encrypted disk** and [follow the installation steps](docs/installation.md#encrypted-installation). Keep your disk passphrase safe. There is no recovery key.

## Benchmarks

Rain ran for one minute in a 1 GiB VM with four virtual CPUs, Web, Mousepad, Garrett and Terminal open. These release-candidate tests used different workloads. The GPU runs still had occasional stalls.

| Test | Result |
| --- | --- |
| GPU · VirGL on RTX 5070 | 119.5 FPS while typing. Three runs with Settings averaged 115.7–119.0 FPS. The longest frame took 263 ms. |
| CPU · Mesa software rendering | 120.0 FPS with background apps and no typing, longest frame 10.8 ms. |
| HTTPS over Tor · 12 visits per build | Median page load fell from 9.58 s to 7.34 s. First text took about 1.38 s on both builds. |
| P2P · 401 KB asset pack over Tor | Median transfer took 3.20 s with one provider, 2.83 s with two and 2.34 s with three. |

[Benchmark details](docs/benchmarks.md) · [All guides](docs/README.md) · [Updates](docs/installation.md#updating-a-system) · [License](LICENSE)
