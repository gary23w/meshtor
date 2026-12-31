# MeshTor OS

A Linux desktop for browsing through Tor, chatting and sharing files. No account required.

**[Download MeshTor OS 0.6.3 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.3/meshtor-os-0.6.3-amd64.iso)** · [Verify the download](docs/installation.md#verify-the-download) · [Release notes](https://github.com/gary23w/meshtor/releases/tag/v0.6.3)

## Try it without installing

1. Mount the ISO as a virtual DVD in a VM, or write it as a disk image to a spare USB drive. **Writing the USB erases it.**
2. Boot from the DVD or USB. The default **Start MeshTor OS live - Automatic global mesh** joins Global. Choose **Private networks only** to skip it.
3. Connect to Wi-Fi or Ethernet. When you see **Tor connected**, open **Internets** to browse. No peers needed.

Live sessions discard changes at shutdown. Public chat is open to everyone. [Privacy and network modes](docs/privacy.md)

## Encrypted installation

**The installer erases the entire selected disk.** Back up your files first. Allow at least 12 GiB of disk space. We recommend a 24 GiB disk and 4 GiB of RAM.

Boot the ISO, choose **Install MeshTor OS - Encrypted disk** and [follow the installation steps](docs/installation.md#encrypted-installation). Keep your disk passphrase safe. There is no recovery key.

## Benchmarks

On a busy host, the 0.6.3 ISO ran Rain for a minute in a 1 GiB VM with four virtual CPUs, Web, Garrett and Terminal open. Both runs missed the 120 FPS target. The P2P tests used pre-release builds.

| Test | Result |
| --- | --- |
| GPU · VirGL on RTX 5070 | 115.5 FPS average, longest frame 342 ms |
| CPU · Mesa software rendering | 117.8 FPS average, longest frame 1.10 s |
| P2P · 3 readers downloading the same 459 KB page over Tor | Median transfer time fell 77.9%, from 11.94 s with one provider to 2.64 s with two |
| P2P · 511 KB site pack over Tor | Median setup took 2.97 s with one provider, 2.49 s with two and 2.55 s with three |

[Benchmark details](docs/benchmarks.md) · [All guides](docs/README.md) · [Updates](docs/installation.md#updating-a-system) · [License](LICENSE)
