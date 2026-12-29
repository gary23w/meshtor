# MeshTor OS

MeshTor OS is a Linux desktop for x86-64 PCs. Boot a temporary live session or install it to an encrypted disk to keep your files, apps, private networks and settings. Boot it, connect to Wi-Fi or Ethernet, and the built-in MeshTor service starts Tor, opens a local web gateway and looks for other MeshTor users. You can browse while you're the only person online. When peers appear, you can talk to them without an account, invite or permanent MeshTor server.

**Preview 0.3.0 · Debian 13 live and installed systems · MeshTor engine 0.5.0**

> **Public chat has an open audience.** The connection to each peer is encrypted. Anyone running a compatible client can become a recipient and save what you send. Keep names, passwords, private room details and sensitive conversations out of public chat.
>
> **This preview has no independent security audit.** The ISO is unsigned. The browser is Firefox ESR configured to use Tor. For high-risk browsing, read the [Tor Project's warning about other browsers](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/) before relying on this system.

![MeshTor live desktop showing a ready web gateway while it looks for peers, with Web, Chat and Games launchers](docs/desktop.png)

[First boot](#first-boot) · [Encrypted installation](#encrypted-installation) · [Chat and files](#chat-and-private-networks) · [Installing apps](#owner-access-and-apps) · [How it connects](#how-it-connects) · [Encryption](#what-is-encrypted) · [Who can see what](#who-can-see-what) · [Commands](#commands) · [Build](#build-the-iso) · [Evidence](#what-we-tested)

## First boot

1. [Build the image](#build-the-iso) or use a copy from a source you trust. Check its SHA-256 against a value obtained independently. If someone can replace the image and checksum together, a matching checksum cannot verify who published the image.
2. Boot the ISO as a virtual DVD in a VM, preferably without a hard disk. Choose **Start MeshTor OS live**. The desktop signs you into a temporary `user` session. Try **Safe graphics** if the display stays blank. The live entry is the default. For persistent storage, follow the [installation steps](#encrypted-installation) instead.
3. Plug in Ethernet or choose **Wi-Fi** and select your network. You need IPv4 connectivity, a reasonably accurate hardware clock and a network that permits Tor. The image disables automatic time synchronization and direct captive portal checks.
4. Wait for **Transport ready**. Open **Web** for an HTTPS site, **Chat** for connected peers, or **Games** to play locally. Run `status` in Terminal to check the connection. Shut down from the desktop when you finish.

| What you see | What it means |
| --- | --- |
| Connecting to Tor or waiting for MeshTor | The local gateway is starting or the network link is down. Check the link and clock. The service retries automatically. |
| Looking for peers | Tor and the local gateway have started. You can try an HTTPS site now. Public chat has nobody to deliver to yet. |
| One or more direct peers | Those peers can receive new chat lines and exchange contact hints with you. The count only covers your immediate neighbors. |

The status check reads a local control socket. The desktop also looks for a default IPv4 route. It cannot guarantee the next site is reachable. Turn off the network adapter if you want a completely disconnected session. Closing Chat leaves global discovery running on a standard boot.

## Encrypted installation

**Installing erases one whole disk.** Use a blank virtual disk for your first trial. Back up data separately and disconnect drives you want to keep. This installer does not resize partitions, set up dual boot, convert a live session or securely erase old data. Selecting the installer alone writes nothing to the target. [Installer source](rootfs/usr/local/lib/meshtor/install.py)

![The second boot menu entry starts the encrypted installer. Live mode remains first.](docs/boot-menu.png)

1. Boot the ISO from a virtual DVD or directly written USB. For installation, use an x86-64 machine with at least 12 GiB of usable disk space. Allow 24 GiB or more for apps and downloads. We recommend at least 4 GiB of RAM. Setup works without a network adapter.
2. Choose **Install MeshTor OS - Encrypted disk**. Check the disk path, size, model and serial when available. Type the entire device path shown on your screen. Press Enter on a blank selection to cancel. The installer excludes the boot medium, read-only storage, mounted devices and active dependent volumes. If it cannot identify the boot medium safely, it stops. Avoid multiboot ISO wrappers.
3. Choose **1** to start global discovery and allow private rooms, or **2** for private networks only. This choice persists across boots. Neither mode makes saved rooms join automatically.
4. Enter a unique disk passphrase twice, then a different login password twice. The console uses a US keyboard and displays nothing while you type. Use 16–128 printable ASCII characters for the disk and 12–128 for login. Avoid leading and trailing spaces. A long, randomly generated passphrase is best. **There is no default password, reset service, escrowed key or recovery code.** Losing the disk passphrase can mean losing every file on the disk.
5. Recheck the target. Type the exact erase confirmation displayed for that device. Any other response cancels. After confirmation, leave the machine powered on. When setup reports that the disk is locked, press Enter to power off, remove the ISO and boot from the installed disk.
6. Enter the disk passphrase at the unlock prompt. At `meshtor login`, type `user` followed by the separate login password when prompted. Use **Lock** when you step away. The desktop also requests a screen lock after ten idle minutes. Type the login password on the dark screen and press Enter to unlock it. Shut down fully to lock the disk.

![An installed MeshTor desktop in private-only mode, showing the unlocked disk and the Lock control](docs/installed.png)

### What disk encryption covers

The [installer](rootfs/usr/local/lib/meshtor/install.py) creates GPT partitions for BIOS boot (2 MiB), EFI (512 MiB), `/boot` (1.5 GiB) and a LUKS2 container using the remaining space. The container holds one ext4 filesystem for the OS, apps, settings, home directory, downloads and saved network codes. It uses Debian cryptsetup with AES-XTS (`aes-xts-plain64`, 512 bits of total XTS key material) and an Argon2id passphrase slot. The installer requests up to 512 MiB for Argon2id. It passes secrets through pipes and writes no unlock key file. The initial RAM filesystem prompts locally for the passphrase. [Debian cryptsetup options](https://manpages.debian.org/trixie/cryptsetup-bin/cryptsetup-luksFormat.8.en.html) · [Debian crypttab](https://manpages.debian.org/trixie/cryptsetup/crypttab.5.en.html)

**The partition table, LUKS header, bootloader, EFI files, kernel and initial RAM filesystem are readable.** Someone with physical access can learn the layout and replace boot code to capture a future passphrase. This preview has no verified boot chain, Secure Boot support or authenticated disk integrity. It protects data at rest on a powered-off machine. A screen lock leaves the disk unlocked, and a VM host can inspect guest memory. Use trusted boot media and hardware. Keep independent, encrypted backups. Formatting the disk does not guarantee removal of older plaintext or copies on other drives. [Debian installation guide](https://www.debian.org/releases/trixie/amd64/ch06s03.en.html)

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

The [network list](rootfs/usr/local/lib/meshtor/networks.py) saves up to 64 names and codes in `~/.local/share/meshtor/networks.json`. The directory is private to the user (0700) and the file has owner-only access (0600). The controls require an installed LUKS2 root and a home on that filesystem. The file relies on disk encryption. Programs running as you or as root can read it while the disk is unlocked. Treat copies of your home directory and its backups as sensitive. The list contains no chat messages, peer list, hosted files or message history.

## Chat and private networks

### Test two computers

Boot the same preview on each computer and open **Chat** on both. Wait for a connected peer in the left column. If you see several neighbors, use **My identity** on each machine and compare the full addresses over a trusted channel. A count of one alone cannot prove that the other computer is yours.

- **Public chat** sends a line to every current direct neighbor. The desktop blocks sending while nobody is connected. If the button is disabled, wait for a link and send a fresh line. Old previews can echo an unsent line on screen.
- **Direct messages** go to one selected neighbor. Choose their label on the left and check the address before typing. The dot indicates unread messages. An unavailable peer never causes a direct message to turn into a broadcast. A grey `v1` entry means the peer needs the newer image to receive direct messages.
- **Queued** counts local outgoing queues that accepted the message. The sender has no proof of delivery or reading. There is no offline inbox. Chats retain up to 150 recent entries per conversation in the window, bounded to 12 conversations. Closing a window discards its local view.

### Create a private room for friends or family

1. Choose **Private network → Create a private network**. This opens a separate network with its own contacts, chat and shared files. Keep the host window open while people join.
2. Choose **Network code**. Give the code to the intended people over an authenticated private channel. The code is a secret. Never post it in public chat.
3. On another computer, choose **Private network**, enter the code and choose **Join**. The code accepts either case and optional dashes. Allow time for the onion service to become reachable. Select **Private room** to address the group, or one member for a direct message.
4. Close the room to leave. Connected members can keep talking over links they already formed. If the original host has left, one member can choose **Re-host** with the same code so newcomers have a starting point. Avoid simultaneous hosts with the same code.

The default boot keeps the global mesh running alongside private rooms. For a session with **no automatic public participation**, choose **Private networks only** in the boot menu. This starts the web gateway and local room controls without opening a public mesh onion service or looking up public introductions. **Chat** opens the private network chooser. The ordinary global peer count excludes private rooms in every mode.

![Private network controls in a private-only session](docs/private-network.png)

People on the same home Wi-Fi follow the same steps. Their connections still use Tor. There is no LAN broadcast, automatic access to home devices, or offline Wi-Fi chat. Up to four private room windows can run at once. Each member can have up to eight direct connections in a room. In a larger or partially connected room, only the sender's direct neighbors receive a group line.

### Share or host files

In a private room select the audience first, then choose **Files → Host files**. Confirm the file selection and audience. A room-wide offer is also announced to later arrivals. Selecting a single member first restricts the offer and download to that peer's full session address.

The sender hosts read-only copies in memory. Only selected regular files are eligible. The limit is 12 files and 16 MiB in total per room. There is no shared drive, incoming LAN socket or remote file path lookup. The recipient picks an offer and chooses **Save copy**. The client checks the length and SHA-256 before creating a new file and refuses to overwrite an existing one. The digest comes from the sender. It checks transfer integrity and cannot establish that a file is safe.

**Stop sharing** removes a hosted copy. Closing the Files panel leaves the room running. Close the room to stop all of its offers. Other members may already have saved copies. [Sharing code](rootfs/usr/local/lib/meshtor/shelf.py)

### What the group code protects

Each new network starts with 128 random bits and a short typo checksum encoded as 29 Base32 characters. The checksum adds no secrecy. Separate BLAKE3 derivation contexts produce the rendezvous seed and the input to the network key derivation. Connections use the engine's Argon2id and Noise link protection. The group uses a separate Arti isolation group, fresh mesh identities and a private peer list. Members exchange contacts inside that network roughly every 12 seconds. The public discovery service never receives the room contact list or code.

The code is a reusable membership secret. A holder can share it, re-create the host's onion identity or impersonate a host. A room member can also run a modified client and record traffic addressed to them. The code authenticates group membership. Names remain unverified. Check addresses independently. To exclude a former member, create a new network and distribute a new code. Re-hosting the same code preserves access for previous holders. A host sees room lines addressed to it. Direct messages between two other connected members travel on their own link. All of this depends on the endpoints being trustworthy. [Network code](src/social.rs) · [Chat client](rootfs/usr/local/lib/meshtor/chat.py)

## How it connects

The same MeshTor service starts separate paths for peer traffic, browsing and name resolution.

```text
Public chat     Chat → local MeshTor → Noise over a Tor onion connection → peer
Private room    Chat → isolated network → individual Noise links over Tor → members
Public website  Firefox → local MeshTor SOCKS5 → Tor circuit → exit → HTTPS site
Onion website   Firefox → local MeshTor SOCKS5 → Tor rendezvous → onion site
DNS tool        System resolver → local MeshTor DNS → Tor resolve request
```

A **direct peer** is one MeshTor link away. Tor still carries the connection. The two computers do not open a direct Internet socket to each other's home address. Onion connections meet inside Tor without a public Internet exit. [Tor's onion service overview](https://community.torproject.org/onion-services/overview/)

### Automatic peer discovery

1. The service starts the embedded Arti Tor client. It creates an onion service for this session, generates a MeshTor key pair and opens the local gateway. No remote user has to be online for this step.
2. Every standard boot uses the same public network label, `official-v1`. It derives two daily onion addresses for introductions. It looks up both addresses concurrently. A participant can volunteer for one randomly chosen address when its lookup fails.
3. An introduction returns **one onion address**. The caller opens a separate onion connection to that address and completes a Noise handshake. The introduction service handles no chat lines, browser requests or private room passwords.
4. Connected peers exchange small contact lists about every 45 seconds. A suggested address has to match the identity learned in the new handshake when an expected mesh address is supplied. Each node keeps at most eight direct neighbors. Lost links time out. Discovery retries more often when alone.

There is no permanent MeshTor hub or official operator approving members. There **are** shared starting points, and Tor itself has its own network infrastructure. The discovery keys are deliberately derivable by anyone. A stranger can answer first, supply their own address, crowd out honest peers, record contacts or divide the network into separate groups. Simultaneous volunteers can collide. Daily rotation changes the introduction addresses. It gives no proof of who answered.

Your session onion address and mesh address can spread beyond your immediate neighbors. An observer who joins can associate those pseudonyms with a time and a set of contacts. Reconnecting can take minutes or fail entirely. In one repeat test, a new node still had no connection after four minutes. If the peer count stays at zero, keep the session open for retries. You can continue to browse with a ready Tor gateway.

### Does a larger mesh make the web faster?

Ordinary web traffic uses your own MeshTor Tor client. Other people's machines never serve as your public web exits in this configuration. A new neighbor adds someone to talk to. It doesn't add their bandwidth to your Firefox download.

The separate private mesh engine can send traffic to a service behind another peer, compare available paths and reuse eligible web resources locally. Every additional mesh hop can also add latency. See the [measured first page loads](#what-we-tested) before assuming a speedup.

## What is encrypted

### Peer to peer

**A direct link** uses `Noise_XXpsk3_25519_ChaChaPoly_BLAKE2s` inside a Tor onion connection. Each side contributes fresh handshake material. X25519 establishes shared secrets, ChaCha20-Poly1305 encrypts and authenticates frames, and BLAKE2s hashes the handshake transcript. The responder sends an encrypted confirmation that the initiator checks before application traffic starts. Invalid authentication tags cause the frame to fail. The public network value alone is insufficient to derive a pair's session keys from captured traffic. [Noise protocol specification](https://noiseprotocol.org/noise.html) · [Handshake code](vendor/meshtor/src/crypto.rs) · [Link setup](vendor/meshtor/src/tor_transport.rs)

**What the key proves depends on the mode.** The automatic mesh derives its shared value from public inputs, including an empty password. It distinguishes the network but grants no exclusive membership. You learn that the peer controls a key for this connection. You still don't know the person's identity. The full mesh address derives from the public key and network using BLAKE3. The short label in Chat shows only five bytes of that address. Never use it to verify a person. [Identity code](vendor/meshtor/src/identity.rs) · [Live network code](src/live.rs)

**Public Chat** sends a separate encrypted copy of each line to each current neighbor. Every recipient is an endpoint that can decrypt it. The live service accepts chat and directory frames and does not rebroadcast other people's messages. There is no global transcript, offline mailbox, delivery receipt or catch-up when someone joins. Local queues are bounded. Busy or disconnected peers can miss messages. Keep each line within 480 UTF-8 bytes. A direct message uses one of these links and goes only to the chosen peer.

**Classic hosted chatrooms** use a separate ID and password. Host a room with `room` and share the connection details over an authenticated private channel. Use `chat - -` to join via hidden prompts. Password-protected networks derive a 32-byte key with Argon2id, a network-specific salt, 64 MiB of memory, three passes and four lanes. Use strong, unique credentials. The room host processes the messages and other room members can read what is shared. A password limits admission. A room member can still use someone else’s nickname.

### When a private mesh route has an intermediate node

The bundled engine distinguishes single-link `Data` frames from forwardable `Routed` frames. For a routed session the two endpoints perform an **additional** `Noise_XX_25519_ChaChaPoly_BLAKE2s` exchange and check that the remote key derives the expected mesh address. Application bytes wait until the session is established. The receiver checks authenticated packet numbers against a 1,024-entry replay window.

A mesh relay removes its outer link protection to route the packet. The inner payload stays encrypted to the destination. The relay can see routing addresses, hop budget, sizes, direction and timing. It can delay or discard packets. The destination can read the delivered content. This protection depends on choosing the right destination address in the first place. Verify sensitive addresses independently. [Endpoint code](vendor/meshtor/src/endpoint.rs) · [Forwarding code](vendor/meshtor/src/forward.rs)

This routed mode applies to private mesh traffic. The default desktop chat uses direct neighbors. Firefox uses the local Tor gateway.

### Browser, proxies and DNS

| Local listener | How to use it | What travels through it |
| --- | --- | --- |
| `127.0.0.1:9150` | SOCKS5 with remote names, e.g. `socks5h://127.0.0.1:9150` | Domain-name TCP connections to ports 80 and 443. Firefox uses this path. |
| `127.0.0.1:8118` | HTTP proxy for HTTPS using `CONNECT` | A tunnel to a named host on port 80 or 443. The application performs TLS. |
| `127.0.0.1:53` | System DNS over UDP or TCP | A single A or AAAA question. The gateway sends the name through Arti and constructs a local reply. |

The listeners bind only to loopback and trust local clients. Applications on the same desktop can use them. Local proxy requests and local DNS questions can contain plain hostnames. The SOCKS, CONNECT and resolver paths use separate Arti isolation groups. Apps using the same listener can share circuits. There is no promise of a fresh circuit per site, tab or request.

Use hostnames with the proxies. They reject literal IP destinations and unsupported ports. DNS refuses `.onion` names. Pass the full onion hostname to SOCKS instead. The resolver does not send your original DNS packet or its extensions to the LAN. For public names, a Tor exit and its resolver can learn the name and return an incorrect answer. A DNS result alone does not authenticate a website. [Gateway code](src/gateway.rs)

**HTTPS still matters.** Tor protects the path through the network. With valid HTTPS, TLS continues from the browser to the website. An exit can usually learn the destination and observe traffic patterns. Plain HTTP exposes the request, response and any unprotected credentials to the exit and the onward network. Never bypass a certificate warning. [Tor's HTTPS guide](https://support.torproject.org/about-tor/security/https-encryption-and-tor/)

## Who can see what

| Observer | Information still available |
| --- | --- |
| Wi-Fi operator, router or ISP | The device on the local link, network address, Tor connections, traffic volume and timing. Connecting to Tor is observable. |
| Tor entry guard | Your source IP and when you use the circuit. A middle relay sees adjacent Tor hops and traffic patterns. |
| Discovery volunteer or peer | Session contact hints and timing. A connected peer also learns your mesh key, address, advertised neighbors and the chat lines delivered to it. |
| Intermediate private mesh node | Routing metadata and ciphertext for forwarded traffic. A node that hosts the target service also sees what that service receives. |
| Public web exit and DNS infrastructure | The public destination, often the name, and traffic patterns. The exit can read or change plaintext HTTP. |
| Website or onion service | What you request, submit, log into or upload, including account identity, cookies and browser characteristics. A public site ordinarily sees the Tor exit IP. |
| Someone controlling this computer or VM host | Potentially the screen, keystrokes, RAM, local requests, keys and plaintext before encryption or after decryption. |

Even with correct encryption, someone observing both ends may correlate timing and volume. A site can associate different visits through a login, browser fingerprint or identifying file. This build makes no claim of perfect anonymity, resistance to a global observer, post-quantum protection or forensic erasure.

### What keeps ordinary apps offline

The [firewall](rootfs/etc/nftables.conf) defaults to dropping input, output and forwarded packets. [NetworkManager waits for the firewall](rootfs/etc/systemd/system/NetworkManager.service.d/guard.conf). Loopback traffic, incoming replies and IPv4 address setup via DHCP are allowed. The image disables host IPv6 and IP forwarding. MeshTor's internal IPv6-shaped addresses stay inside its protocol.

Only two locked service accounts can initiate non-loopback IPv4 TCP connections under these rules. The rules block several local address ranges and TCP DNS ports 53 and 853. Ordinary desktop apps get no general outbound socket access. NetworkManager ignores DHCP DNS and requests a randomized MAC where supported. Wi-Fi association, local link traffic and DHCP necessarily happen outside Tor.

- [`meshtor.service`](rootfs/etc/systemd/system/meshtor.service) runs the public mesh and web gateway as `meshnet`. If it stops, its browser proxies and DNS listener disappear. An ordinary application can still open its own loopback socket, but it cannot use that to open an external connection directly. The firewall stays active.
- [`mesh-tools.service`](rootfs/etc/systemd/system/mesh-tools.service) runs selected private mesh commands separately as `meshcli`. The [terminal wrapper](rootfs/usr/local/bin/meshtor) checks the caller, allowed arguments and terminal handles. These commands can still establish their own Tor sessions when the public gateway is down. Disconnect the adapter to stop all network activity.

The firewall trusts the **account** opening a socket. It cannot tell whether the bytes are Tor. A compromised service, privileged process, kernel or modified image could defeat the policy. Local apps also share one `user` account and X11 desktop. Don't run untrusted applications or leave the unlocked session unattended.

### What remains after shutdown

[Firefox policy](rootfs/etc/firefox/policies/policies.json) sets private browsing, HTTPS-only mode, remote SOCKS DNS and resistance to fingerprinting. It disables direct proxy fallback, DNS over HTTPS, WebRTC, HTTP/3, telemetry and several background requests. Some sites will fail. Firefox ESR differs from Tor Browser in its fingerprint and isolation protections. Private browsing still lets sites identify you during the session.

Live boot requests a temporary overlay, no persistence, no swap and no hibernation. Service data lives under `/run`, the system journal is volatile, and the two service units discard standard output and error. The public chat daemon has bounded in-memory queues and writes no transcript. Visible messages, terminal scrollback, Wi-Fi credentials, browser state and Tor keys may remain accessible during the session. Changing an introduction address does not erase that data.

Powering off discards the normal live session. It cannot retract messages, erase remote logs or clear copies made by a VM snapshot, host swap, external disk, screenshot or a recipient. Live mode has no persistence. Files you deliberately export need their own protection.

An installed system retains user files, app data, system settings, passwords for saved Wi-Fi connections and potentially identifying metadata such as file histories and a stable machine ID on encrypted storage. The journal remains volatile. Apps can also create their own logs and cache files. A private Firefox window can still leave downloaded files. Reusing an account, private group code or browser profile can link sessions. Use the live option when you want a fresh desktop.

## Owner access and apps

The normal live desktop logs into `user`, with root locked. For software installation, choose **Owner session** in the boot menu. Set a temporary root password directly on the VM or computer's console. It stays off the command line. The desktop still runs as `user`. There is no built-in administrator password or automatic passwordless elevation. The person controlling the boot media and console controls this live system.

On an installed system, root starts locked and the `user` account can use `sudo` with its login password. Run `sudo passwd root` only if you want to enable a separate root password. Changing a login or root password does not change the disk passphrase.

Open **Tools → Software**, choose **Refresh catalog**, search by package name and choose **Install one package**. Authenticate at the terminal when requested. For an installed system, use `sudo apt update`, `apt search hello` and `sudo apt install hello` from Terminal. For a live Owner session use the temporary root password with the following commands.

```bash
su -
apt update
apt search hello
apt install hello
exit
```

[APT configuration](rootfs/etc/apt/apt.conf.d/95meshtor) sends Debian repository traffic through `socks5h://127.0.0.1:9150/`. The image uses HTTPS repositories with certificate checking and Debian archive signatures. APT resolves remote names through the proxy. [Debian proxy documentation](https://manpages.debian.org/trixie/apt/apt-transport-http.1.en.html) · [Debian archive authentication](https://manpages.debian.org/trixie/apt/apt-secure.8.en.html)

Installing packages executes code with administrative privileges. Use trusted packages only. A root process can change the firewall. An installed app that needs direct sockets, UDP or a custom port may fail. The package catalog, installed apps, downloads and temporary root password disappear with the live session. Installed systems retain package changes. Check free memory before large installs. Browser downloads alone do not install applications.

**Tools** includes a file manager, text editor, system monitor and Python 3. For Python projects use `python3 -m venv myenv` and `source myenv/bin/activate`. Git, pip, nano, jq, curl, wget, ZIP tools and manual pages are included. Package installers other than APT may need their own proxy configuration.

**Games** opens The Sunless Reach, hosting and joining a multiplayer world, and 40 installed puzzles. Use **Next** for more puzzles. Multiplayer games and classic hosted rooms use their own ID and password. Keep those credentials separate from private network codes.

## Commands

Open **Terminal** and type the command directly. `meshtor` alone lists the available tools.

| Command | Purpose |
| --- | --- |
| `status` · `wifi` | Check the gateway and direct peer count or open the network picker. |
| `web` · `web https://example.org` | Launch a private Firefox window. |
| `proxies` · `dns example.org` | Show local proxy settings or request IPv4 records through the system resolver. |
| `chat` · `chat --terminal` | Open Chat or the terminal public channel. The terminal view excludes direct messages. |
| `friends` · `share` | Create, join or re-host a private group. Select Files inside the room. |
| `tools` · `apps` | Open the utilities menu or the Debian software manager. |
| `games` · `sunless` | Browse the game library or play The Sunless Reach directly. Move with the arrow keys and quit with Q. |
| `room` · `chat - -` | Host a separate room or enter its network ID and password at the prompts. |
| `host` · `play - -` | Host or join a separate multiplayer game. |
| `serve` · `connect - -` | Start or join a separate private mesh. |
| `directory` · `find` | Run or search an optional directory. Treat listings as untrusted. |
| `keygen` · `bench` | Generate an example address or run the engine’s local benchmark. |

Private sessions use their own credentials. Keep them out of the public channel, shell history and screenshots. The OS wrapper exposes a subset of the engine's options. A custom external proxy, a general-purpose TUN interface and public web exit hosting are outside this desktop configuration.

## Build the ISO

Use a clean, trusted x86-64 Linux build VM. The project includes the MeshTor engine source and Cargo lockfile in [vendor/meshtor](vendor/meshtor). No separate website checkout is needed. The desktop uses Openbox, tint2 and a small [Python launcher](rootfs/usr/local/bin/mesh-home). The image includes Debian packages and selected non-free Wi-Fi firmware.

Use a recent stable Rust toolchain with Cargo (tested with 1.97.1), a C/C++ build toolchain and these Debian build packages. The build needs network access for Cargo dependencies and Debian packages. The runtime firewall applies inside the booted image.

```bash
sudo apt-get update
sudo apt-get install build-essential pkg-config libssl-dev ca-certificates \
  debootstrap debian-archive-keyring squashfs-tools util-linux
bash build.sh
sudo bash assemble.sh
(cd out && sha256sum --check SHA256SUMS)
```

[build.sh](build.sh) stages the Rust sources, runs the release tests with Tor enabled and places three programs in `out/bin/`. [assemble.sh](assemble.sh) uses root for debootstrap, chroots, temporary mounts and image assembly. Review it and [configure.sh](configure.sh) first. Run `configure.sh` only through the assembler inside the image. Move any previous image, checksums and package list out of `out/` before rebuilding.

- `out/meshtor-os-0.3.0-preview-amd64.iso` includes the live desktop and offline installer.
- `out/SHA256SUMS` contains its checksum and `out/packages.txt` records the installed package versions.
- Debian mirrors change over time. Rebuilds may produce a different hash. This source repository does not distribute a signed binary release.

To try a build with QEMU and KVM, install `qemu-system-x86` on the build host and run the following as a normal user. This example creates a networked VM without a hard disk. It will contact Tor and participate in public discovery.

```bash
qemu-system-x86_64 -enable-kvm -cpu host -m 2304 -smp 2 \
  -nic user,model=virtio-net-pci -boot d \
  -cdrom out/meshtor-os-0.3.0-preview-amd64.iso
```

Use `-nic none` in place of the networking option for an offline trial. To try the installer, add a **new, empty** virtual disk to this example. Run `qemu-img create -f qcow2 meshtor-test.qcow2 24G` in a fresh directory and add `-drive file=meshtor-test.qcow2,format=qcow2,if=virtio` to QEMU. Select the installer from the ISO. After setup powers off, remove the `-cdrom` argument and change `-boot d` to `-boot c`. Keep the same virtual disk. Physical storage and Wi-Fi hardware remain untested.

### Updating a system

**Live sessions** should use the latest trusted ISO. The 0.3.0 image adds the installer and keeps the 0.2.0 chat protocol. The preview disables unattended package and browser updates. Shut down, obtain reviewed source or a trusted replacement image, verify it and boot the new media. Keep the previous working image until the new one boots. Re-enter the Wi-Fi settings you need. An existing standalone MeshTor installation does not change when you boot this OS. There is no automatic migration or in-place OS upgrade.

**Installed systems** can update Debian packages through MeshTor with `sudo apt update` and `sudo apt upgrade`. Reboot after kernel updates. MeshTor-specific programs and policy files come from the image and have no automatic update channel. Back up your files and network codes in encrypted storage before moving to another image. Running the installer again erases the selected disk.

## What we tested

### Preview 0.3.0 checks

These local checks used disposable virtual disks in QEMU/KVM. They cover the preview builds tested here. They do not certify privacy, hardware compatibility or resistance to physical tampering.

- The release suite passed 362 tests with Tor enabled. On Linux, run `python3 -B tests/test_install.py`, `python3 -B tests/test_networks.py` and `python3 -B tests/test_shelf.py` for 19 additional offline checks. These use mocks or temporary files and issue no partitioning commands.
- Canceling at the last confirmation left a blank disk image's SHA-256 unchanged. In a separate test, the default live session left a previously installed encrypted disk unmounted and its SHA-256 unchanged. The installed home file and saved network list were unavailable in the live session.
- We installed offline, removed the virtual DVD, rejected a wrong passphrase and required a separate login. We checked the LUKS2 mapping, inactive swap, screen lock and the installed desktop. The disk booted with both UEFI and legacy BIOS. A LUKS header inspection showed the configured AES-XTS mode and an Argon2id slot using 524,288 KiB.
- With private-only mode selected, we refreshed the Debian catalog through the local proxy, installed GNU Hello and saved a private network. After a full shutdown and another boot, the test file and settings were intact, Hello ran, global discovery stayed off, and the saved code opened a new host session. Forgetting the network removed its local record. This check did not measure how long another peer would take to reconnect.
- After stopping the gateway, the firewall remained active, the local HTTPS proxy refused connections, a direct request to a test address timed out and the resolver configuration still pointed at loopback. These checks do not rule out every possible network leak.

### Preview 0.2.0 checks

- The Linux release suite passed 362 tests. Run `python3 -B tests/test_shelf.py` for five additional offline tests covering transfers, audience checks, bad data, file limits and overwrite prevention.
- On live Tor, three test daemons in an isolated discovery network formed a separate three-member private group by 62 seconds. We verified group sends, direct messages, rejection of a stale destination and isolation from a second private group. Public delivery checks finished by 126 seconds. Two members exchanged a 32,000-byte frame after the original host left. A second run of the same test with fresh identities linked the private group by 113 seconds and finished public delivery checks by 171 seconds. Both runs passed. These times include a deliberate wait before starting the other two daemons. They do not predict a specific join time. Run `python3 tests/live_social.py --live-tor out/bin/live` on Linux to repeat this test with new credentials. No public chat messages are sent by the test.
- In two QEMU guests, we re-hosted and joined a private network, sent a room line and exchanged direct messages through the desktop. One machine hosted a package manifest. The other saved it through Files. An independent SHA-256 comparison matched the original.
- We set a temporary owner password at boot, confirmed the desktop remained `user`, authenticated with `su -`, updated APT and installed and ran GNU Hello. After stopping the MeshTor gateway, an update failed at the loopback proxy. We also launched the game library, Net, the multiplayer host command and the Tools panel. These are selected checks on a preview build. Physical hardware and every included game have not been tested.
- We booted the private-only entry, verified that terminal public chat was unavailable, resolved a public name through the gateway and created a private room through Chat.

### Earlier 0.1.0 desktop and network checks

- The Linux release suite passed 360 tests with Tor support enabled. A second build from the committed assembly scripts passed its image checksum check. Its package versions matched the preview and its ISO hash differed.
- The preview booted under QEMU/KVM with legacy BIOS and UEFI. We opened the Web, Chat, Games and Terminal launchers. Firefox rendered a public HTTPS page through the local gateway with zero connected chat peers. In a separate boot with no network adapter, the desktop reported offline, public DNS returned no address and the local game ran.
- In the guest, system DNS, SOCKS5 and HTTPS CONNECT succeeded. With `meshtor.service` deliberately stopped, TCP connections to local ports 9150, 8118 and 53 failed. Direct guest connections to a test address on ports 443 and 53 were blocked, firewall drop counts increased and name lookup failed. The service was restarted. These checks cover specific failure cases. They leave other network conditions and possible leaks untested.

We ran two isolated peer trials on one Linux host over live Tor. Each used a new test network label and separate state for each daemon. Times for the first pair are measured from the start of the trial. We started the second daemon about a minute into each run.

| Trial | First two peers | After one peer left |
| --- | --- | --- |
| 1 | Exchanged random chat lines both ways by 92 seconds | A fresh third peer linked by 129 seconds from the start of the trial. |
| 2 | Exchanged random chat lines both ways by 95 seconds | The replacement peer failed to link within 245 seconds of its readiness check. |

**Reconnection is not guaranteed.** These measurements predate the concurrent introduction lookups in 0.2.0. Both runs detected the departure. Only one found the replacement within the test window. The second run also passed DNS over UDP and TCP and HTTPS through both proxies. These trials cannot establish a typical join time or the size of the public mesh.

The **Boot diagnostics** menu entry writes local checks to the serial console. The optional `meshtor.qa` kernel argument with that entry enables a [network test](rootfs/usr/local/lib/meshtor/test-boot) against `0rcus.vercel.app` and temporarily stops and restarts the gateway. Normal startup runs neither diagnostic. For a separate live Tor peer test on the build host, use `python3 tests/live_peers.py --live-tor out/bin/live`. It needs Linux, available loopback ports, space in `/dev/shm` and Internet access. It uses a fresh discovery label, makes DNS and HTTPS requests to `example.com` and removes its test state on exit.

### Measured first page loads

[94 browser timings](bench/timings.csv) from 14 successful live Tor test networks compare the private mesh engine before and after the changes. Each version had two direct, three relayed and two mixed test networks. One additional setup failed on a local connection before navigation and was replaced. These are Chrome visits to a controlled site reached through a MeshTor forward. They measure the engine independently of the ISO's public Firefox gateway.

| Page and path | Visits per version | 0.4.0 median | 0.5.0 median | Change in time |
| --- | ---: | ---: | ---: | ---: |
| First load, direct | 10 | 2,183.5 ms | 2,384.5 ms | +9.2% |
| First load, relay | 15 | 4,468 ms | 4,742 ms | +6.1% |
| Repeat, direct | 4 | 796.5 ms | 985.5 ms | +23.7% |
| Repeat, relay | 6 | 1,841.5 ms | 2,023.5 ms | +9.9% |
| Light page, relay | 6 | 4,202.5 ms | 4,020.5 ms | −4.3% |
| Relay with simultaneous 128 KiB transfer | 6 | 4,491.5 ms | 4,415 ms | −1.7% |

**The main first loads took longer in this sample.** The two mixed cases finished slightly faster. Positive changes in the table mean longer waits. Tor paths varied, several visits shared each network and the sample is small. These results cannot establish a general speed gain or attribute a difference to a particular code change.

Timing begins at navigation after the Tor and mesh connections are ready. The page fetches CSS, JavaScript, six images and a fresh update. The ready check waits for decoded images and a paint opportunity. The main gallery has 236,538 bytes of static data available and the light page has 59,964. Every completed visit received its expected fresh update. See the [network harness](bench/live_pages.py) and [browser checks](bench/pages.cjs).

To repeat one network of each kind, install Python 3.10+, Pillow, Node.js and Playwright with Chromium on the Linux build host. These opt-in tests open temporary onion services on live Tor. Give every run a new output name. Set `BENCH_CHROME` to select an installed Chrome executable.

```bash
binary=out/bin/meshtor
digest=$(sha256sum "$binary" | cut -d' ' -f1)
python3 bench/live_pages.py --live-tor "$binary" "$digest" bench/results/relay-1.json
python3 bench/live_pages.py --live-tor --direct "$binary" "$digest" bench/results/direct-1.json
python3 bench/live_pages.py --live-tor --scenario mixed --paths 2 "$binary" "$digest" bench/results/mixed-1.json
```

## License

The project source uses the [MIT license](LICENSE). Debian packages, firmware and third-party libraries retain their own licenses. Installed package copyright files are under `/usr/share/doc/` in the live system.
