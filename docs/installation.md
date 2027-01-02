# Install and update MeshTor OS

[All guides](README.md) · [Download MeshTor OS](../README.md)

## Verify the download

Download the [0.7.4 ISO](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-os-0.7.4-amd64.iso) and [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.7.4/SHA256SUMS). Open a terminal in the download folder and run the command for your system.

| System | Command |
| --- | --- |
| Windows PowerShell | `Get-FileHash .\meshtor-os-0.7.4-amd64.iso -Algorithm SHA256` |
| Linux | `sha256sum meshtor-os-0.7.4-amd64.iso` |
| macOS | `shasum -a 256 meshtor-os-0.7.4-amd64.iso` |

Compare all 64 characters with the ISO entry in SHA256SUMS. Uppercase and lowercase are equivalent. If they differ, discard the download.

```text
5fd01aed20bb130b8b1c509b3e98257c7a9bad9bfe0944c3d9ff9f96e3784553  meshtor-os-0.7.4-amd64.iso
```

The ISO is unsigned. Matching hashes help detect corruption. For stronger assurance, check the value through an independent trusted source. Someone who replaces both the ISO and the checksum can make them match.

## Prepare a VM or USB drive

On Windows with WSLg or Linux with KVM, the [optional QEMU launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-launcher-0.7.4.zip) keeps an accelerated desktop in proportion when you resize its window. Extract the ZIP, put the verified ISO beside its README and follow the [host setup instructions](build.md#trying-a-build). Check the ZIP against [SOURCE-SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.7.4/SOURCE-SHA256SUMS).

- **Virtual machine** — Create a 64-bit Linux VM. Select the ISO as its virtual DVD and boot from it. You can skip the virtual hard disk for a live session. For an encrypted install, attach a new blank virtual disk. See the [QEMU examples](build.md#trying-a-build).
- **USB drive** — Back up the USB drive first. Use a disk image writer, select the ISO as the source, check the target drive and write the image directly. **This erases the USB drive.** Copying the ISO as a file will not make a blank USB bootable. Restart the PC and select the USB drive from its boot menu.

## First boot

Boot from your USB drive or virtual DVD and choose **Start MeshTor OS live**. If the display stays blank, try **Safe graphics**. To keep files across boots, follow the [installation steps](#encrypted-installation).

A new live session starts in **Standard**. Each mesh link uses encrypted, padded records. For scheduled cover traffic, wait for **TOR READY** and turn on **Settings → Config → TFC mode**. [Check the bandwidth cost](tfc.md#bandwidth-and-privacy) before using it on a metered connection. The two roles under **Offline file transfer** disable networking completely.

![Live administrator prompt before entering a password in a live VM](live-password.png)

1. Choose a [private password for sudo](desktop.md#owner-access-and-apps) and type it twice. Use 12 to 128 printable ASCII characters on the US keyboard layout. No characters appear while you type. It expires at shutdown. Click the hat at the left of the taskbar to open Start.
2. Plug in Ethernet or choose **Wi-Fi** and select your network. For Tor you need IPv4 connectivity, a reasonably accurate hardware clock and a network that permits Tor. The image disables automatic time synchronization and direct captive portal checks.
3. When Home shows **TOR READY**, open **Web** to choose a network or enter an HTTPS or .onion address in the browser, **Chat** for connected peers, or **Games** to play locally. Run `status` in Terminal to check the connection. Shut down from the desktop when you finish.

| What you see | What it means |
| --- | --- |
| CONNECTING | The local gateway is starting or the network link is down. Check the link and clock. The service retries automatically. |
| TOR READY with 0 direct peers | You can browse on Global now. MeshTor keeps looking for peers automatically. Public chat has nobody to deliver to yet. |
| One or more direct peers | Open **Chat** to talk to your neighbors or **Web → Discover** to look for shared Internets. The count only covers your direct connections. Public posts, replies and signed listings can travel farther. |

The status check reads a local control socket. The desktop also looks for a default IPv4 route. It cannot guarantee the next site is reachable. Turn off the network adapter if you want a completely disconnected session. Closing Chat leaves global discovery running on a standard boot.

[![The live Loom Start panel with Garrett and network status](loom-start.png)](desktop.md)

Open [the desktop tour](desktop.md) to try Mail, browse the onion library or create an Internet.

When you boot **Private networks only**, the Private Internet window lets you enter an invitation or an onion address that offers one. Check the design choice before joining. Choose **Skip** to start without joining.

![Private startup in the 0.7.0 UEFI live guest](private-start.png)

### Check your Tor connection

In **Global**, open **Web** and enter [https://check.torproject.org/](https://check.torproject.org/) in the address bar. The Tor Project checks whether that request came through a Tor exit. This works with zero MeshTor peers because Web uses your computer’s own Tor gateway. If the page says you aren’t using Tor, stop browsing and check your [network mode and firewall](privacy.md#what-keeps-ordinary-apps-offline).

For a separate check of the peer connection, open **Chat** and exchange a message with a connected neighbor. Anyone who receives a public message can save or forward it. Use a [private room](networks.md#create-a-private-room-for-friends-or-family) for a conversation with friends.

Global [chooses relays automatically](privacy.md#how-global-chooses-a-connection) using reply times and queued traffic. You can leave discovery running while you browse. A site may still block Tor, and a login can identify you even after a successful Tor check. [Who can see what](privacy.md#who-can-see-what)

## Encrypted installation

**Installing erases one whole disk.** Use a blank virtual disk for your first trial. Back up data separately and disconnect drives you want to keep. This installer does not resize partitions, set up dual boot, convert a live session or securely erase old data. Selecting the installer alone writes nothing to the target. [Installer source](../rootfs/usr/local/lib/meshtor/install.py)

![The second boot menu entry starts the encrypted installer. Live mode remains first.](boot-menu.png)

1. Boot the ISO from a virtual DVD or directly written USB. For installation, use an x86-64 machine with at least 12 GiB of usable disk space. Allow 24 GiB or more for apps and downloads. We recommend at least 4 GiB of RAM. Setup works without a network adapter.
2. Choose **Install MeshTor OS - Encrypted disk**. Check the disk path, size, model and serial when available. Type the entire device path shown on your screen. Press Enter on a blank selection to cancel. The installer excludes the boot medium, read-only storage, mounted devices and active dependent volumes. If it cannot identify the boot medium safely, it stops. Avoid multiboot ISO wrappers.
3. Choose **1** for Global, **2** for private networks only or **3** for offline LAN access. This choice persists across boots. Saved Internets and rooms require a selection to reconnect.
4. Enter a unique disk passphrase twice, then a different login password twice. The console uses a US keyboard and displays nothing while you type. Use 16–128 printable ASCII characters for the disk and 12–128 for login. Avoid leading and trailing spaces. A long, randomly generated passphrase is best. **There is no default password, reset service, escrowed key or recovery code.** Losing the disk passphrase can mean losing every file on the disk.
5. Recheck the target. Type the exact erase confirmation displayed for that device. Any other response cancels. After confirmation, leave the machine powered on. When setup reports that the disk is locked, press Enter to power off, remove the ISO and boot from the installed disk.
6. Enter the disk passphrase at the unlock prompt. At `meshtor login`, type `user` followed by the separate login password when prompted. Use **Lock** when you step away. The desktop also requests a screen lock after ten idle minutes. Type the login password on the dark screen and press Enter to unlock it. Shut down fully to lock the disk.

![Installed desktop layout in Loom with Lock in the sidebar and the unlocked disk indicator below](loom-installed.png)

*Installed-mode preview of Home. The lower left of the sidebar has the Lock control. The status bar shows whether you are on the installed system or a live session.*

### What disk encryption covers

The [installer](../rootfs/usr/local/lib/meshtor/install.py) creates GPT partitions for BIOS boot (2 MiB), EFI (512 MiB), `/boot` (1.5 GiB) and a LUKS2 container using the remaining space. The container holds one ext4 filesystem for the OS, apps, settings, home directory, downloads and saved network codes. It uses Debian cryptsetup with AES-XTS (`aes-xts-plain64`, 512 bits of total XTS key material) and an Argon2id passphrase slot. The installer requests up to 512 MiB for Argon2id. It passes secrets through pipes and writes no unlock key file. The initial RAM filesystem prompts locally for the passphrase. [Debian cryptsetup options](https://manpages.debian.org/trixie/cryptsetup-bin/cryptsetup-luksFormat.8.en.html) · [Debian crypttab](https://manpages.debian.org/trixie/cryptsetup/crypttab.5.en.html)

**The partition table, LUKS header, bootloader, EFI files, kernel and initial RAM filesystem are readable.** Someone with physical access can learn the layout and replace boot code to capture a future passphrase. This release has no verified boot chain, Secure Boot support or authenticated disk integrity. It protects data at rest on a powered-off machine. A screen lock leaves the disk unlocked, and a VM host can inspect guest memory. Use trusted boot media and hardware. Keep independent, encrypted backups. Formatting the disk does not guarantee removal of older plaintext or copies on other drives. [Debian installation guide](https://www.debian.org/releases/trixie/amd64/ch06s03.en.html)

The installed system starts from a clean copy of the ISO. It has no automatic login, live owner service or installer. Sleep and hibernation are disabled, no disk swap is configured, and the initial RAM filesystem has resume disabled. The installer writes the UEFI fallback loader on the chosen disk without changing the firmware boot list. Some machines require selecting that disk in the firmware menu. [GRUB install options](https://manpages.debian.org/trixie/grub2-common/grub-install.8.en.html)

| Data | Live session | Installed system |
| --- | --- | --- |
| Files, installed apps, desktop and Wi-Fi settings | Normally discarded at shutdown | Stored on the encrypted root filesystem |
| Named private network codes | No save control | Saved only when you choose **Save network** |
| Global discovery preference | Selected at boot | Selected during installation |
| Chat view, queued messages and hosted copies | Memory only | Memory only |
| MeshTor transport state and service keys | Under `/run` | Under `/run`, recreated at boot |
| Explicitly saved incoming files | In the live overlay unless exported | Persist inside the encrypted home folder by default |

### Save and reopen a private network

On an installed system, create or join a room, wait for it to open, and choose **Save network**. Give it a local name. After a restart, choose **Private network → Saved networks** and select **Join** if someone is hosting, or **Re-host** if the host has left. **Forget** removes your local record. It cannot revoke someone else's copy or guarantee forensic erasure. Create a fresh group code to change membership.

The [network list](../rootfs/usr/local/lib/meshtor/networks.py) saves up to 64 names and codes in `~/.local/share/meshtor/networks.json`. The directory is private to the user (0700) and the file has owner-only access (0600). The controls require an installed LUKS2 root and a home on that filesystem. The file relies on disk encryption. Programs running as you or as root can read it while the disk is unlocked. Treat copies of your home directory and its backups as sensitive. The list contains no chat messages, peer list, hosted files or message history.

## Updating Agent Garrett

The [0.7.4 release](release-0.7.4.md) includes the signed Agent Garrett 1.1.80 package and a separate [MeshTor build of the desk](build.md#checking-garrett-before-release). A newer user-installed Garrett takes precedence. A version without MeshTor theme support uses its own theme controls.

In a regular **Web** tab, open [Agent Garrett downloads](https://gary23w.github.io/agent-garrett/) and click **Upgrade Garrett on MeshTor OS**. You can also use **Upgrade Agent Garrett** in the MeshTor OS section. Confirm with **Check and install** in the browser toolbar. Closing that notice cancels the request. Only the local updater chooses and verifies the package. Wait for **Done**. An open app can finish its work. The launcher uses the updated version the next time you open Garrett.

The original 0.6.0 ISO predates the button. On an encrypted installation from that image, the owner can [enable upgrades once](https://gary23w.github.io/agent-garrett/meshtor.html#setup). The setup package checks for the original browser and launcher before adding support. Restart Web afterward. MeshTor OS 0.6.1 and later include the updater. Skip this setup on those versions.

To rebuild the older setup ZIP, use the [0.6.0 compatibility source](https://github.com/gary23w/meshtor/tree/c07d38b93d8bdd8c6c3b0f98fe5afbcade5ce382) and run `python3 tools/garrett_setup.py --build meshtor-setup.zip` there. It retains the browser interface used by the original account window.

Each upgrade uses the signed Agent Garrett APT repository through MeshTor and checks the new executable before switching versions. The app files live under `~/.local/share/meshtor/garrett` for each Linux user. The existing profile, proxy settings and desktop permissions stay in effect. Updates in a live session last until shutdown. This updates only Agent Garrett.

## Updating a system

**Moving to MeshTor OS 0.7.4** requires new boot media. Updating Agent Garrett alone leaves the operating system unchanged. Run `status --version` to check the booted version.

**Check your peers before upgrading.** MeshTor OS 0.7.2, 0.7.3 and 0.7.4 share [link v6](tfc.md). Upgrade older peers and relays together. Use 0.7.4 at both ends for the latest reconnection and file transfer improvements. Global web access still works with zero peers when Tor is ready.

**Live sessions** disappear at shutdown. Save anything you need to encrypted storage first. Download the ISO and SHA256SUMS from the same release. Verify the hash, write the ISO to fresh media and boot it. Keep the previous working image until you have tested the new one. You may need to enter Wi-Fi settings again. Booting the live OS does not change a standalone MeshTor installation.

**Installed systems** can update Debian packages through MeshTor with `sudo apt update` and `sudo apt upgrade`. Reboot after kernel updates. MeshTor-specific programs and policy files come from the image and have no automatic update channel. Debian package updates alone will not upgrade an older installation to 0.7.4. Make a verified encrypted backup of your files, settings, saved network keys and invitations. Try 0.7.4 live before reinstalling. **Running the installer again erases the entire selected disk.**
