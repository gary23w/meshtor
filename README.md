# MeshTor OS

A Linux desktop for browsing through Tor, chatting and sharing files. No account required.

**[Download MeshTor OS 0.6.2 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.6.2/meshtor-os-0.6.2-amd64.iso)** · [Verify the download](docs/installation.md#verify-the-download) · [Release notes](https://github.com/gary23w/meshtor/releases/tag/v0.6.2)

## Try it without installing

1. Mount the ISO as a virtual DVD in a VM, or write it as a disk image to a spare USB drive. **Writing the USB erases it.**
2. Boot from the DVD or USB. The default **Start MeshTor OS live - Automatic global mesh** joins Global. Choose **Private networks only** to skip it.
3. Connect to Wi-Fi or Ethernet. When you see **Tor connected**, open **Internets** to browse. No peers needed.

Live sessions discard changes at shutdown. Public chat is open to everyone. [Privacy and network modes](docs/privacy.md)

## Encrypted installation

**The installer erases the entire selected disk.** Back up your files first. Allow at least 12 GiB of disk space. We recommend a 24 GiB disk and 4 GiB of RAM.

Boot the ISO, choose **Install MeshTor OS - Encrypted disk** and [follow the installation steps](docs/installation.md#encrypted-installation). Keep your disk passphrase safe. There is no recovery key.

## Preview benchmarks

These VM tests used development builds after 0.6.2. Both rendering tests missed the 120 FPS pacing target.

| Test | Result |
| --- | --- |
| GPU · Rain on VirGL, 4 virtual CPUs | 115.6 FPS average |
| CPU · Rain in software, 2 virtual CPUs, busy host | 106.8 FPS average, with a 1.95 s stall |
| P2P · 3 readers downloading the same 459 KB page over Tor | Median transfer time fell 77.9%, from 11.94 s with one provider to 2.64 s with two |

[Benchmark details](docs/benchmarks.md) · [All guides](docs/README.md) · [Updates](docs/installation.md#updating-a-system) · [License](LICENSE)
