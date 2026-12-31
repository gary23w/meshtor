# MeshTor OS

MeshTor OS is a Linux desktop for x86-64 PCs. Open **Internets** to explore the Global mesh or create an Internet for your household, friends or devices. Each Internet has its own signed front page and private names. You can publish a directory listing, share a private invitation or connect two computers without an Internet connection. No MeshTor account or subscription is required.

**[Download MeshTor OS 0.6.2 for x86-64](https://github.com/gary23w/meshtor/releases/download/v0.6.2/meshtor-os-0.6.2-amd64.iso)** · [SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.2/SHA256SUMS) · [Release notes and source files](https://github.com/gary23w/meshtor/releases/tag/v0.6.2)

MeshTor OS 0.6.2 · Debian 13 · MeshTor engine 0.5.0 · Live session or encrypted installation

```text
05e94fa28093bbf921e6fc3c2242358045320321b53b00150549c8e37bf72018  meshtor-os-0.6.2-amd64.iso
```

> **Privacy depends on the mode you choose.** The default boot joins Global. Switching Internets leaves Global discovery running. For private participation only, select **Private networks only** at boot. For local cable or LAN use, select **Offline peers on a local network**. LAN peers see your local address. No mode guarantees anonymity.

> **Public chat has an open audience.** The connection to each peer is encrypted. Anyone running a compatible client can become a recipient and save what you send. Keep names, passwords, private room details and sensitive conversations out of public chat.
>
> **This release has no independent security audit.** The ISO is unsigned. MeshTor Web uses WebKitGTK and a separate Tor isolation group for each site session. For high-risk browsing, read the [Tor Project's warning about other browsers](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/) before relying on this system.

## What’s new in 0.6.2

**Agent Garrett 1.1.79 is ready on first boot.** Each new image includes the latest stable Linux release verified during the build. One-click upgrades are built in for later releases. In a regular MeshTor Web tab, open [Agent Garrett downloads](https://gary23w.github.io/agent-garrett/), click **Upgrade Garrett on MeshTor OS** and wait for **Done**. This works immediately after booting the live image or installing to an encrypted disk. The app also uses Garrett’s standard sign-in page.

See the [release notes](docs/release-0.6.2.md), [Garrett upgrade instructions](#updating-agent-garrett) and [OS installation guidance](#updating-a-system).

## Using the desktop

- Live mode opens automatically as `user`. Choose **MeshTor OS live → Sign in as user** at boot for a login prompt. The live password is `meshtor`. Anyone with the image knows it. Use **Owner session** to set a temporary root password, then run `su -` in Terminal.
- On an installed system, unlock the disk and sign in as `user`. Open **Settings → Accounts** or run `accounts` to change your password or create a standard Linux account. Choose **Settings → Sign out** to switch users. Save your work first. The live password does not unlock an encrypted install.
- The taskbar shows a single row of apps. Click the silhouette to open **Agent Garrett**. **Browse, Build and Play** are still available through Home and share the same login and network. Press **Super+Space** and open **Shortcuts** for a guide to window controls, workspaces, the launcher and Web.
- In a user-created Tor Internet, select **Publish files** to share a small static site, guides or a Debian package for one hour. Recipients select **Get verified files** and can separately enable **Share verified files**. Websites open in a restricted local reader. The Internet owner signs the collection. A signature says who published it and cannot establish that a file is safe.
- Use **Software → Shared apps** or `apps --shared` to review a package. The installer requires owner privileges and checks the exact file against a freshly authenticated Debian catalog over Tor. Installation can bring in dependencies and run privileged code.
- In MeshTor Web, type search words and press Enter, then choose **Search DuckDuckGo**. The query goes to DuckDuckGo Lite on its onion service. To use its own search form, open the DuckDuckGo shortcut on a new tab. Search suggestions stay off. DuckDuckGo sees searches you send.
- [Live browser results](docs/edge-preview.md#live-tor-results) include incomplete loads and network usage. More peers can supply shared material. Regular site requests continue through each machine’s own Tor connection.

**Agent Garrett is optional.** Open it from the taskbar. Desktop control and access to dedicated browser tabs are off by default. Enabling them lets the agent read and operate those tabs and manage windows. Editing in Neovim requires a second choice. The app also has local tools with your Linux account’s permissions. Keep personal logins separate. Hosted chat sends prompts and tool results to Garrett and can use credits. Signing in identifies you to the service. [Release 0.6.0 sign-in and local mode](docs/edge-preview.md#agent-garrett)

**Create account** opens [Garrett’s default login page](https://agent.garrettstimpson.ca/login). To connect the desktop app, choose **Open Garrett → Sign in with Agent Garrett**. The same hosted page opens through Tor and keeps the authorization request that returns you to the app. Garrett controls the page’s appearance. Use email in the dedicated window. External sign-in providers require a separate browser. **Restart sign-in** clears the temporary browser session and opens the original request again. It won’t resubmit a form. If the request expires, start again from the app.

**Share public text** inside a Tor Internet by choosing **Publish public text**. Other members can choose **Read from peers**, then **Share verified copy**. Providers can see that someone requested a copy. Recipients can keep the text and link. The owner signature identifies the publisher within this Internet. It cannot prove the linked website wrote the text.

**Browser defaults changed since 0.5.0.** Regular tabs allow images, JavaScript, user-initiated media and third-party HTTPS resources. This helps sites load and increases exposure to tracking. Press **F10** and turn off **JavaScript and media** or select **Text only** before visiting a site.

[Getting started](#first-boot) · [Browser privacy](#privacy-in-meshtor-web) · [Live tests](docs/edge-preview.md) · [Build the ISO](#build-the-iso)

![Global front page with the 0rcus palette, peer count and local onion library](docs/preview-global.png)

### Choose an appearance

**0rcus** is the default, inspired by [0rcus](https://0rcus.vercel.app/). To switch to the blue and mint palette, select **Use Standard** on the launcher or open **Internets**, choose the sliders at the top right and select **Switch to Standard theme**. Use the same control to switch back. The launcher, wallpaper, window borders, panel and local start page update together. Already open MeshTor tools keep their colors until reopened. Third-party websites and applications control their own designs.

The choice stays in `~/.config/meshtor/appearance`. A live session discards it at shutdown. An installation keeps it on the encrypted root filesystem. The desktop choice stays local. The **Page accent** on a hosted Internet belongs to its signed page. The 0rcus design uses locally bundled [Chakra Petch](rootfs/usr/local/share/fonts/meshtor/chakrapetch-OFL.txt) and [Rajdhani](rootfs/usr/local/share/fonts/meshtor/rajdhani-OFL.txt).

### Browse onion sites

MeshTor OS opens **MeshTor Web** from **Internets**, the `web` command and desktop HTTP/HTTPS links. The [small browser](rootfs/usr/local/lib/meshtor/web.py) uses Debian’s WebKitGTK engine. It opens your selected local page without contacting a search provider. Use **Ctrl+L** to enter a full v3 onion address or an HTTPS hostname. Use the field **inside** the page for private `.mesh` names. **Alt+Home** closes the site and returns to Internets. **Ctrl+R** retries a page and **Esc** stops a slow connection.

### Privacy in MeshTor Web

Press **F10** to open the **Page** menu. Checkmarks show the permissions in the active tab. Web pages run separately from the local Internets view. The dedicated Garrett tool tabs keep scripts and third-party resources off.

| What you do | What MeshTor Web does |
| --- | --- |
| Open a site | Creates a [disposable WebKit session](https://webkitgtk.org/reference/webkit2gtk/2.42.3/ctor.WebsiteDataManager.new_ephemeral.html) and a temporary local SOCKS5 listener with a separate [Arti isolation group](https://docs.rs/arti-client/0.44.0/arti_client/struct.TorClient.html#method.isolated_client). |
| Navigate within the same scheme and hostname | Reuses the session, in-memory data and eligible Tor connections. Cookies can identify you during this session. |
| Turn off **Third-party HTTPS resources** | Restricts the site to its own resources. Some styles, images and sign-ins may stop working. |
| Turn off **JavaScript and media** or use **Text only** | Disables scripts and third-party requests. Text only also removes images and forms. **Ctrl+I** toggles images separately in ordinary browsing. Save unfinished forms before changing settings that reload the page. |
| Change scheme or hostname | Starts a new site session with the tab’s permission settings. Cross-site form submissions and unsolicited pop-ups are restricted. |
| Select **New private session** | Reopens the address with a fresh session. The new route can share a guard or exit IP with the old route. URLs, accounts and behavior can still link sessions. |
| Return home, close the tab or change Internets | Releases the site session. Saved files and clipboard contents can remain. |

The [browser](rootfs/usr/local/lib/meshtor/web.py) uses UTC and English language preferences. It disables WebRTC, WebGL and Web Audio, rejects third-party cookies and refuses certificate exceptions. Its [content policy](rootfs/usr/local/lib/meshtor/destinations.py) blocks downloadable fonts and restricts frames, with a narrow exception for verification widgets. The [gateway](src/gateway.rs) limits plain HTTP in Web to the selected onion host. Losing the private route stops browsing.

**MeshTor Web does not match Tor Browser’s fingerprinting protection.** WebKitGTK has a distinct fingerprint. The viewport margins do not hide every screen or hardware attribute. With scripts allowed, canvas readback and other device signals can still identify you. Even without scripts, servers can observe request headers, TLS characteristics and behavior. The [Tor Project describes its own protections](https://support.torproject.org/tor-browser/features/fingerprinting-protections/) and [recommends Tor Browser for anonymity](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/). This release has no independent security audit.

Open **Internets** and press `/` or click **Find a site**. This filters the 19 bundled [destinations and sources](rootfs/usr/local/lib/meshtor/browser/sites.json) on the device. Select a site to inspect the complete address, compare it with the publisher's current address, then choose **Open via Tor**. Sources include the [Tor Project](https://onion.torproject.org/), [Debian](https://onion.debian.org/), [The Guardian](https://www.theguardian.com/help/insideguardian/2022/may/30/guardian-launches-tor-onion-service), [Proton](https://proton.me/tor) and [Riseup](https://riseup.net/security/network-security/tor). A listing does not guarantee availability, safety or future ownership.

There are no site probes, remote fonts or remote icons on startup. The globe is an illustration. The live peer count comes from the local transport. Web access needs a working Tor gateway and permission on the active Internet. It works with zero direct peers. Private Internets start with web access off. The LAN-only boot hides the library. Browser logins can identify you. [Tor onion services](https://community.torproject.org/onion-services/overview/) authenticate and encrypt the onion connection. A page can still lead you to ordinary sites. Verify the destination and use HTTPS on the public web.

![Launcher on an installed system in offline mode](docs/preview-desktop.png)


[First boot](#first-boot) · [Internets and devices](#internets-and-devices) · [Encrypted installation](#encrypted-installation) · [Chat and files](#chat-and-private-networks) · [Installing apps](#owner-access-and-apps) · [How it connects](#how-it-connects) · [Encryption](#what-is-encrypted) · [Who can see what](#who-can-see-what) · [Commands](#commands) · [Build](#build-the-iso) · [Evidence](#what-we-tested)

## First boot

1. Download the ISO above or [build the image](#build-the-iso). Check its SHA-256 against a value obtained independently. If someone can replace the image and checksum together, a matching checksum cannot verify who published the image.
2. Boot the ISO as a virtual DVD in a VM, preferably without a hard disk. Choose **Start MeshTor OS live**. The desktop signs you into a temporary `user` session. Try **Safe graphics** if the display stays blank. The live entry is the default. For persistent storage, follow the [installation steps](#encrypted-installation) instead.
3. Plug in Ethernet or choose **Wi-Fi** and select your network. For Tor you need IPv4 connectivity, a reasonably accurate hardware clock and a network that permits Tor. The image disables automatic time synchronization and direct captive portal checks.
4. Wait for **Tor connected** (**Transport ready** in 0.4.0). Open **Internets** to choose a network or enter an HTTPS or .onion address in the browser, **Chat** for connected peers, or **Games** to play locally. Run `status` in Terminal to check the connection. Shut down from the desktop when you finish.

| What you see | What it means |
| --- | --- |
| Connecting to Tor or waiting for MeshTor | The local gateway is starting or the network link is down. Check the link and clock. The service retries automatically. |
| Looking for peers | Tor and the local gateway have started. You can try an HTTPS site now. Public chat has nobody to deliver to yet. |
| One or more direct peers | Those peers can receive new chat lines and exchange contact hints with you. The count only covers your immediate neighbors. |

The status check reads a local control socket. The desktop also looks for a default IPv4 route. It cannot guarantee the next site is reachable. Turn off the network adapter if you want a completely disconnected session. Closing Chat leaves global discovery running on a standard boot.

![Live desktop with Internets, Chat, Games, Private network, Files and Tools](docs/desktop.png)

## Internets and devices

An Internet is a set of pages hosted by its owner, with its own signing key, membership key and local `.mesh` names. The same name can lead to different content in two Internets. For example, a family can publish a notice at `home.mesh` and a temperature at `air.mesh`. A workshop can reuse `air.mesh` for a different sensor. You choose which Internet is active for the desktop.

| Boot choice | How to join | What leaves the machine |
| --- | --- | --- |
| Global, the default | Select a listing in **Discover Internets** or choose **Join by invitation** | Global discovery and direct peer traffic over Tor. The local web gateway starts enabled on the Global page. |
| Private networks only | Exchange invitations privately. No Global listings or discovery. | Private peer connections over Tor. The base page permits Tor web access. |
| Offline peers on a local network | Enter the invitation and the host's private IPv4 address | Local network setup and encrypted peer connections on TCP 9467. No Tor, web proxy or public DNS. |

### Start an Internet

1. Open **Internets → Create Internet**. Choose a name and color. Leave **List on Global** unchecked for invitation-only access. A passphrase is optional in all modes. If you use one, choose a unique, randomly generated passphrase of at least 14 characters.
2. On an encrypted installation, select **Save access keys** if you want to keep ownership after reboot. Losing the owner's signing key means losing the ability to publish updates to that Internet. A visitor invitation cannot restore it.
3. Select **Edit front page** to change the welcome text and page accent for everyone. Use **Add page** to give a sensor or notice a name such as `garden.mesh`. The owner can publish up to 16 pages with a label and a reading of up to 640 bytes each. The name `home.mesh` is reserved. Pages display text. They cannot run remote JavaScript, operate actuators or connect to other devices on your LAN.
4. Choose **Invite** to reveal the invitation. Send it through a trusted channel. Send the passphrase separately. Compare the entire owner ID with your visitors over an independent channel. An invitation is a credential. Avoid posting it in public chat, screenshots, shell commands or public issue reports.
5. Stay on that Internet while hosting. Closing the browser leaves the service running. **Leave**, switching to another Internet, shutting down or losing the host connection stops delivery. There is no permanent hosting service. A lost connection or a fresh Tor rendezvous can take minutes to recover.

### Find, visit and switch

Global shows signed listings from your current direct neighbors. If a listing is open, anyone receiving it can join. A locked listing exposes the title, owner key and passphrase-protected invitation. Listings refresh while the owner hosts and expire after about 75 seconds without a refresh. The list can be empty when there are no peers or nobody is listing. It is a local view of the network. MeshTor has no central catalog or permanent directory server. Discovery is best effort and can take minutes or time out. You can use an invitation from a trusted host without first finding each other on Global.

Use **Join** or **Join by invitation**, then wait for **Owner signature verified**. That message verifies the key in the invitation. A stranger can use any display name, so compare the full owner ID. **My Internets** switches the entire desktop's selected Internet. Switching closes its old page connection, discards the visitor's received pages and replaces the local DNS names and Tor gateway isolation groups. Open Chat windows, independent terminal tools and Global discovery have their own sessions. The gateway revokes the site route on a switch. MeshTor Web closes the view when its route ends or the local page reports a change. Switching cannot erase downloads, clipboard contents, other apps or remote account activity. Close browsers before switching sensitive sessions.

Use **Settings** to choose a personal name and which page to open first. Use the sliders on Global to change its welcome message and page accent locally. On a visitor's Internet the owner's pages stay signed. A visitor can change their own starting page without changing anyone else's view. Reopen **Internets** or use the browser’s Home button to return to your selected start page. A fresh OS boot starts on its configured base page. Choose a saved Internet to reconnect or resume hosting.

**Save current profile & keys** records a profile on the encrypted installation. After saving, changes to that profile are saved automatically. **Remove saved copy** keeps the current session in memory. **Forget this Internet** leaves it and removes its local entry. Neither operation invalidates copies held by others. To exclude someone who has the membership secret, create a new Internet and share its invitation only with the intended group.

### Personal DNS and IoT readings

Use the **.mesh bar inside Internets** to open names. The top browser address bar is for websites. The [gateway](src/gateway.rs) answers registered `.mesh` names locally over UDP and TCP with a zero-lifetime IPv4 loopback address, returns no IPv6 address, and rejects unknown private names. It refuses `.mesh` destinations on both Tor proxies. The local page viewer selects the named data. This release provides no arbitrary HTTP hosting, LAN scanning, port forwarding or public DNS registration.

User-created Internets begin with the Tor web proxies and public DNS blocked. In a Tor boot, **Settings → Allow web and public DNS through Tor** opts the local gateways back in for the current Internet. This changes access for all apps using the gateways, including APT. It cannot enable direct connections. Opening or closing a network's gateways or changing the DNS name set also ends in-flight proxy connections. The dedicated MeshTor terminal client and Chat are separate.

In an owner session, run `mesh-page` to print the selected **public owner ID**. Record that ID once when setting up your sensor. An update is refused if the desktop switches to a different Internet. Pipe one printable line into the command. Use real sensor output in place of the sample temperature.

```sh
owner=$(mesh-page)
printf '%s\n' '22.5 C' | mesh-page "$owner" air.mesh 'Air temperature'
dns air.mesh
```

Visitors request a fresh signed snapshot roughly every 10 seconds. Readings are visible to all members, who can copy them. This is a small dashboard for sharing data. Avoid using it for safety-critical controls.

![A second offline VM opens the signed Greenhouse temperature page in Firefox](docs/sensor.png)

### Two computers without the Internet

Boot both in **Offline peers on a local network** or install with network mode **3**. Use a direct Ethernet cable, a switch or a local Wi-Fi network that permits peer communication. The offline Ethernet profile uses link-local addressing, so a router is optional. The host chooses **Create Internet → Invite** and shares its invitation and reachable address. The other user selects **Join by invitation** and supplies both. Use `ip -br -4 address` to check addresses. An offline invitation works only in offline mode. A saved LAN address may need replacing after the host changes networks.

The [offline firewall](rootfs/etc/nftables-offline.conf) limits peer links to private and link-local IPv4 ranges and the MeshTor service. The owner listens while hosting. A joining node connects only to the literal address supplied by its user. The two endpoints use the MeshTor Noise handshake over that connection. LAN operators can observe addresses, connection timing and sizes. Ordinary network configuration such as Wi-Fi association and DHCP can also be visible. Tor chatrooms and Internet package downloads require a Tor boot.

### How access and signatures work

- The [page service](rootfs/usr/local/lib/meshtor/pages.py) generates a random 128-bit membership secret and a separate Ed25519 signing key. The owner ID is the first 128 bits of SHA-256 of the signing public key. A public listing is signed with that key. A visitor sends a fresh random challenge to request an update. The signature covers the challenge and the document. The viewer checks the expected owner's public key, document format, size and revision before displaying the data. [Ed25519 implementation](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/)
- Without a passphrase the invitation contains the membership secret. With a passphrase, scrypt derives a 32-byte key using the owner public key and a domain label as salt, with N = 65,536, r = 8 and p = 1. AES-256-GCM wraps the membership secret with a fresh 12-byte nonce and binds the mode and owner key. Unwrapping happens locally. A person who copies the invitation can try passphrases offline. Protect it even when locked. [scrypt](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/) · [AES-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/)
- Tor mode derives separate contact and link keys from the membership secret. Private links use new mesh identities. Members know the shared secret and can interfere with rendezvous or deny service. They cannot sign a new page with the owner's identity using that secret alone. Recurring owner keys, titles and membership can link visits. Unlisting cannot undo earlier publication.
- The [browser service](rootfs/usr/local/lib/meshtor/portal.py) listens on `127.0.0.1:9173`. Requests for state and changes require a local origin, matching Host and a request token. The viewer blocks framing and third-party scripts, displays peer text as data and requests no browser caching. Local software running as you can still use this API, read the clipboard or access unlocked files. The service trusts the local desktop.
- The live session keeps profiles in memory. Saved entries on installed systems use `~/.local/share/meshtor/internets.json` with owner-only permissions. Saved data may include decrypted membership keys, signing keys, owner page contents, a LAN host address and settings. Saving grants future access without retyping the invitation passphrase. The LUKS2 volume protects those files when locked. Programs running under your account can read them while unlocked. Protect backups accordingly.

## Encrypted installation

**Installing erases one whole disk.** Use a blank virtual disk for your first trial. Back up data separately and disconnect drives you want to keep. This installer does not resize partitions, set up dual boot, convert a live session or securely erase old data. Selecting the installer alone writes nothing to the target. [Installer source](rootfs/usr/local/lib/meshtor/install.py)

![The second boot menu entry starts the encrypted installer. Live mode remains first.](docs/boot-menu.png)

1. Boot the ISO from a virtual DVD or directly written USB. For installation, use an x86-64 machine with at least 12 GiB of usable disk space. Allow 24 GiB or more for apps and downloads. We recommend at least 4 GiB of RAM. Setup works without a network adapter.
2. Choose **Install MeshTor OS - Encrypted disk**. Check the disk path, size, model and serial when available. Type the entire device path shown on your screen. Press Enter on a blank selection to cancel. The installer excludes the boot medium, read-only storage, mounted devices and active dependent volumes. If it cannot identify the boot medium safely, it stops. Avoid multiboot ISO wrappers.
3. Choose **1** for Global, **2** for private networks only or **3** for offline LAN access. This choice persists across boots. Saved Internets and rooms require a selection to reconnect.
4. Enter a unique disk passphrase twice, then a different login password twice. The console uses a US keyboard and displays nothing while you type. Use 16–128 printable ASCII characters for the disk and 12–128 for login. Avoid leading and trailing spaces. A long, randomly generated passphrase is best. **There is no default password, reset service, escrowed key or recovery code.** Losing the disk passphrase can mean losing every file on the disk.
5. Recheck the target. Type the exact erase confirmation displayed for that device. Any other response cancels. After confirmation, leave the machine powered on. When setup reports that the disk is locked, press Enter to power off, remove the ISO and boot from the installed disk.
6. Enter the disk passphrase at the unlock prompt. At `meshtor login`, type `user` followed by the separate login password when prompted. Use **Lock** when you step away. The desktop also requests a screen lock after ten idle minutes. Type the login password on the dark screen and press Enter to unlock it. Shut down fully to lock the disk.

![An installed MeshTor desktop in private-only mode, showing the unlocked disk and the Lock control](docs/installed.png)

### What disk encryption covers

The [installer](rootfs/usr/local/lib/meshtor/install.py) creates GPT partitions for BIOS boot (2 MiB), EFI (512 MiB), `/boot` (1.5 GiB) and a LUKS2 container using the remaining space. The container holds one ext4 filesystem for the OS, apps, settings, home directory, downloads and saved network codes. It uses Debian cryptsetup with AES-XTS (`aes-xts-plain64`, 512 bits of total XTS key material) and an Argon2id passphrase slot. The installer requests up to 512 MiB for Argon2id. It passes secrets through pipes and writes no unlock key file. The initial RAM filesystem prompts locally for the passphrase. [Debian cryptsetup options](https://manpages.debian.org/trixie/cryptsetup-bin/cryptsetup-luksFormat.8.en.html) · [Debian crypttab](https://manpages.debian.org/trixie/cryptsetup/crypttab.5.en.html)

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

The [network list](rootfs/usr/local/lib/meshtor/networks.py) saves up to 64 names and codes in `~/.local/share/meshtor/networks.json`. The directory is private to the user (0700) and the file has owner-only access (0600). The controls require an installed LUKS2 root and a home on that filesystem. The file relies on disk encryption. Programs running as you or as root can read it while the disk is unlocked. Treat copies of your home directory and its backups as sensitive. The list contains no chat messages, peer list, hosted files or message history.

## Chat and private networks

### Test two computers

Boot the same release in Global mode on each computer and open **Chat** on both. Wait for a connected peer in the left column. If you see several neighbors, use **My identity** on each machine and compare the full addresses over a trusted channel. A count of one alone cannot prove that the other computer is yours.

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

For Chat, people on the same home Wi-Fi follow the same steps. Their connections still use Tor. There is no LAN broadcast, automatic access to home devices, or offline Wi-Fi chat. The four private connection slots are shared with Internets. An active owner or visitor uses one slot. Each member can have up to eight direct connections in a room. In a larger or partially connected room, only the sender's direct neighbors receive a group line.

### Share or host files

In a private room select the audience first, then choose **Files → Host files**. Confirm the file selection and audience. A room-wide offer is also announced to later arrivals. Selecting a single member first restricts the offer and download to that peer's full session address.

The sender hosts read-only copies in memory. Only selected regular files are eligible. The limit is 12 files and 16 MiB in total per room. There is no shared drive, incoming LAN socket or remote file path lookup. The recipient picks an offer and chooses **Save copy**. The client checks the length and SHA-256 before creating a new file and refuses to overwrite an existing one. The digest comes from the sender. It checks transfer integrity and cannot establish that a file is safe.

**Stop sharing** removes a hosted copy. Closing the Files panel leaves the room running. Close the room to stop all of its offers. Other members may already have saved copies. [Sharing code](rootfs/usr/local/lib/meshtor/shelf.py)

### What the group code protects

Each new network starts with 128 random bits and a short typo checksum encoded as 29 Base32 characters. The checksum adds no secrecy. Separate BLAKE3 derivation contexts produce the rendezvous seed and the input to the network key derivation. Connections use the engine's Argon2id and Noise link protection. The group uses a separate Arti isolation group, fresh mesh identities and a private peer list. Members exchange contacts inside that network roughly every 12 seconds. The public discovery service never receives the room contact list or code.

The code is a reusable membership secret. A holder can share it, re-create the host's onion identity or impersonate a host. A room member can also run a modified client and record traffic addressed to them. The code authenticates group membership. Names remain unverified. Check addresses independently. To exclude a former member, create a new network and distribute a new code. Re-hosting the same code preserves access for previous holders. A host sees room lines addressed to it. Direct messages between two other connected members travel on their own link. All of this depends on the endpoints being trustworthy. [Network code](src/social.rs) · [Chat client](rootfs/usr/local/lib/meshtor/chat.py)

## How it connects

In a Tor boot, MeshTor starts separate paths for peer traffic, browsing and name resolution.

```text
Internet page   Browser → loopback viewer → private MeshTor connection → owner
Public chat     Chat → local MeshTor → Noise over a Tor onion connection → peer
Private room    Chat → isolated network → individual Noise links over Tor → members
Public website  Browser → local MeshTor SOCKS5 → Tor circuit → exit → HTTPS site
Onion website   Browser → local MeshTor SOCKS5 → Tor rendezvous → onion site
DNS tool        System resolver → local MeshTor DNS → Tor resolve request
```

A **direct peer** is one MeshTor link away. In the two Tor modes, Tor still carries the connection. The two computers do not open a direct Internet socket to each other's home address. Onion connections meet inside Tor without a public Internet exit. [Tor's onion service overview](https://community.torproject.org/onion-services/overview/)

### Automatic peer discovery

1. The service starts the embedded Arti Tor client. It creates an onion service for this session, generates a MeshTor key pair and opens the local gateway. No remote user has to be online for this step.
2. Every standard boot uses the same public network label, `official-v1`. It derives two daily onion addresses for introductions. Lookups run independently. In 0.5.0 a participant can start volunteering for one randomly chosen address while a slow first lookup finishes. Each isolated node draws a delay of 35 to 52 seconds. After that delay it can move its volunteer role to the other address once if that lookup fails. No central directory, IP discovery or persistent contact cache is involved.
3. An introduction returns **one onion address**. The caller opens a separate onion connection to that address and completes a Noise handshake. The introduction service handles no chat lines, browser requests or private room passwords.
4. The endpoint with the lower mesh address confirms just one authenticated link if both ends dial at once. A neighbor change can trigger a contact update after 550 milliseconds, with a further update after about 10 seconds when multiple neighbors are present. The usual interval is 45 seconds. A suggested address has to match the identity learned in the new handshake when an expected mesh address is supplied. Each node keeps at most eight direct neighbors. Lost links time out. Discovery retries more often when alone.

There is no permanent MeshTor hub or official operator approving members. There **are** shared starting points, and Tor itself has its own network infrastructure. The discovery keys are deliberately derivable by anyone. A stranger can answer first, supply their own address, crowd out honest peers, record contacts or divide the network into separate groups. Simultaneous volunteers can collide. Daily rotation changes the introduction addresses. It gives no proof of who answered.

Your session onion address and mesh address can spread beyond your immediate neighbors. An observer who joins can associate those pseudonyms with a time and a set of contacts. Reconnecting can take minutes or fail entirely. In one repeat test, a new node still had no connection after four minutes. If the peer count stays at zero, keep the session open for retries. You can continue to browse with a ready Tor gateway.

### Does a larger mesh make the web faster?

Ordinary web traffic uses your own MeshTor Tor client. Other people's machines never serve as your public web exits in this configuration. A new neighbor adds someone to talk to. It doesn't add their bandwidth to your web download.

The separate private mesh engine can send traffic to a service behind another peer, compare available paths and reuse eligible web resources locally. Every additional mesh hop can also add latency. See the [measured first page loads](#what-we-tested) before assuming a speedup.

## What is encrypted

### Peer to peer

**A direct Tor link** uses `Noise_XXpsk3_25519_ChaChaPoly_BLAKE2s` inside a Tor onion connection. Each side contributes fresh handshake material. X25519 establishes shared secrets, ChaCha20-Poly1305 encrypts and authenticates frames, and BLAKE2s hashes the handshake transcript. The responder sends an encrypted confirmation that the initiator checks before application traffic starts. Invalid authentication tags cause the frame to fail. The public network value alone is insufficient to derive a pair's session keys from captured traffic. [Noise protocol specification](https://noiseprotocol.org/noise.html) · [Handshake code](vendor/meshtor/src/crypto.rs) · [Link setup](vendor/meshtor/src/tor_transport.rs)

**What the key proves depends on the mode.** The automatic mesh derives its shared value from public inputs, including an empty password. It distinguishes the network but grants no exclusive membership. You learn that the peer controls a key for this connection. You still don't know the person's identity. The full mesh address derives from the public key and network using BLAKE3. The short label in Chat shows only five bytes of that address. Never use it to verify a person. [Identity code](vendor/meshtor/src/identity.rs) · [Live network code](src/live.rs)

**Public Chat** sends a separate encrypted copy of each line to each current neighbor. Every recipient is an endpoint that can decrypt it. The live service accepts chat and directory frames and does not rebroadcast other people's messages. There is no global transcript, offline mailbox, delivery receipt or catch-up when someone joins. Local queues are bounded. Busy or disconnected peers can miss messages. Keep each line within 480 UTF-8 bytes. A direct message uses one of these links and goes only to the chosen peer.

**Classic hosted chatrooms** use a separate ID and password. Host a room with `room` and share the connection details over an authenticated private channel. Use `chat - -` to join via hidden prompts. Password-protected networks derive a 32-byte key with Argon2id, a network-specific salt, 64 MiB of memory, three passes and four lanes. Use strong, unique credentials. The room host processes the messages and other room members can read what is shared. A password limits admission. A room member can still use someone else’s nickname.

### When a private mesh route has an intermediate node

The bundled engine distinguishes single-link `Data` frames from forwardable `Routed` frames. For a routed session the two endpoints perform an **additional** `Noise_XX_25519_ChaChaPoly_BLAKE2s` exchange and check that the remote key derives the expected mesh address. Application bytes wait until the session is established. The receiver checks authenticated packet numbers against a 1,024-entry replay window.

A mesh relay removes its outer link protection to route the packet. The inner payload stays encrypted to the destination. The relay can see routing addresses, hop budget, sizes, direction and timing. It can delay or discard packets. The destination can read the delivered content. This protection depends on choosing the right destination address in the first place. Verify sensitive addresses independently. [Endpoint code](vendor/meshtor/src/endpoint.rs) · [Forwarding code](vendor/meshtor/src/forward.rs)

This routed mode applies to private mesh traffic. The default desktop chat uses direct neighbors. The default browser uses the local Tor gateway.

### Browser, proxies and DNS

| Local listener | How to use it | What travels through it |
| --- | --- | --- |
| `127.0.0.1:9150` | SOCKS5 with remote names, e.g. `socks5h://127.0.0.1:9150` | Domain-name TCP connections to ports 80 and 443 for APT and other apps. |
| Temporary loopback port | MeshTor Web | One isolation group per open site session, revoked when its control socket closes. |
| `127.0.0.1:8118` | HTTP proxy for HTTPS using `CONNECT` | A tunnel to a named host on port 80 or 443. The application performs TLS. |
| `127.0.0.1:53` | System DNS over UDP or TCP | A single A or AAAA question. The gateway sends the name through Arti and constructs a local reply. |

The local DNS and web gateway listeners bind only to loopback and trust local clients. Applications on the same desktop can use them. Local proxy requests and local DNS questions can contain plain hostnames. The SOCKS, CONNECT and resolver paths use separate Arti isolation groups. Apps using the same listener can share circuits. MeshTor Web has separate short-lived listeners. Its site sessions can share Tor bootstrap state and guards while using separate circuits. The listeners trust processes on the same machine. Do not run untrusted software alongside sensitive sessions.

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

In the Tor boot modes, only two locked service accounts can initiate non-loopback IPv4 TCP connections under these rules. The rules block several local address ranges and TCP DNS ports 53 and 853. Ordinary desktop apps get no general outbound socket access. NetworkManager ignores DHCP DNS and requests a randomized MAC where supported. Wi-Fi association, local link traffic and DHCP necessarily happen outside Tor.

- [`meshtor.service`](rootfs/etc/systemd/system/meshtor.service) runs the public mesh and web gateway as `meshnet`. If it stops, its browser proxies and DNS listener disappear. An ordinary application can still open its own loopback socket, but it cannot use that to open an external connection directly. The firewall stays active.
- [`mesh-tools.service`](rootfs/etc/systemd/system/mesh-tools.service) runs selected private mesh commands separately as `meshcli`. The [terminal wrapper](rootfs/usr/local/bin/meshtor) checks the caller, allowed arguments and terminal handles. These commands can still establish their own Tor sessions when the public gateway is down. Disconnect the adapter to stop all network activity.

The firewall trusts the **account** opening a socket. It cannot tell whether the bytes are Tor. A compromised service, privileged process, kernel or modified image could defeat the policy. Local apps also share one `user` account and X11 desktop. Don't run untrusted applications or leave the unlocked session unattended.

### What remains after shutdown

If you install Firefox ESR, the bundled [Firefox policy](rootfs/etc/firefox/policies/policies.json) sets private browsing, HTTPS-only mode, remote SOCKS DNS and resistance to fingerprinting. It disables direct proxy fallback, DNS over HTTPS, WebRTC, HTTP/3, telemetry and several background requests. Some sites will fail. Firefox ESR differs from Tor Browser in its fingerprint and isolation protections. Private browsing still lets sites identify you during the session.

Live boot requests a temporary overlay, no persistence, no swap and no hibernation. Service data lives under `/run`, the system journal is volatile, and the two service units discard standard output and error. The public chat daemon has bounded in-memory queues and writes no transcript. Visible messages, terminal scrollback, Wi-Fi credentials, browser state and Tor keys may remain accessible during the session. Changing an introduction address does not erase that data.

Powering off discards the normal live session. It cannot retract messages, erase remote logs or clear copies made by a VM snapshot, host swap, external disk, screenshot or a recipient. Live mode has no persistence. Files you deliberately export need their own protection.

An installed system retains user files, app data, system settings, passwords for saved Wi-Fi connections and potentially identifying metadata such as file histories and a stable machine ID on encrypted storage. The journal remains volatile. Apps can also create their own logs and cache files. A private browser window can still leave downloaded files. Reusing an account, private group code or browser profile can link sessions. Use the live option when you want a fresh desktop.

## Owner access and apps

The normal live desktop logs into `user`, with root locked. The public password `meshtor` authenticates only the standard live account. `su` by itself asks for the root password. `sudo passwd root` requires an administrator. For software installation, choose **Owner session** in the boot menu. Set a temporary root password directly on the VM or computer's console. It stays off the command line. The desktop still runs as `user`. There is no built-in administrator password or automatic passwordless elevation. The person controlling the boot media and console controls this live system.

Each installed account has its own home directory, desktop settings and saved Internets. Only the administrator can add accounts or install system packages through Software. Sign-out closes applications and the active account’s local portal. Screen lock keeps applications running. All users share the same unlocked disk, boot settings and installed packages. Administrators can access other users’ files. Power off to lock the disk.

On an installed system, root starts locked and the `user` account can use `sudo` with its login password. Run `sudo passwd root` only if you want to enable a separate root password. Changing a login or root password does not change the disk passphrase.

**To add Firefox ESR in MeshTor OS**, connect to Global or another Internet with web access. Run `apps` in Terminal and choose **5**. The installer refreshes Debian’s catalog and asks you to approve the package installation. Run `firefox-esr` from Terminal afterward. MeshTor Web remains the default. The standard live session keeps administrator access locked. Use the **Owner session** for a temporary install or install MeshTor OS on an encrypted disk to keep the browser and updates. Installing any browser alone does not grant it network access. It must support MeshTor's local proxy.

In a Tor session with web access enabled, run `apps` in Terminal, choose **Refresh catalog**, search by package name and choose **Install one package**. Authenticate at the terminal when requested. For an installed system, use `sudo apt update`, `apt search hello` and `sudo apt install hello` from Terminal. For a live Owner session use the temporary root password with the following commands.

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
| `agent-garrett` · `accounts` | Open Agent Garrett or manage installed Linux accounts. |
| `status` · `wifi` | Check the gateway and direct peer count or open the network picker. |
| `web` · `web https://example.org` | Open the selected Internet’s start page or a specific web address in the default browser. |
| `mesh-page` | Show your active owner ID or publish a device reading. See [Internets and devices](#internets-and-devices). |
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

Use a recent stable Rust toolchain with Cargo (tested with 1.97.1), a C/C++ build toolchain and these Debian build packages. The build needs network access for Cargo dependencies, Debian packages and the latest stable Agent Garrett release. [The installer](install-garrett.sh) checks the signed package list with the same release key used by the desktop updater. It verifies the x86-64 Linux archive and runs the bundled launcher as an unprivileged user inside the image. An absolute `GARRETT_ARCHIVE` path can supply the archive locally. The file must match the current signed checksum, and release discovery still requires network access. The runtime firewall applies inside the booted image.

```bash
sudo apt-get update
sudo apt-get install build-essential pkg-config libssl-dev ca-certificates curl \
  debootstrap debian-archive-keyring squashfs-tools util-linux python3 gpg gpgv genisoimage
bash build.sh
sudo bash assemble.sh
(cd out && sha256sum --check SHA256SUMS)
```

[build.sh](build.sh) stages the Rust sources, runs the release tests with Tor enabled and places three programs in `out/bin/`. [assemble.sh](assemble.sh) uses root for debootstrap, chroots, temporary mounts and image assembly. Review it and [configure.sh](configure.sh) first. Run `configure.sh` only through the assembler inside the image. Move any previous image, checksums and package list out of `out/` before rebuilding.

- `out/meshtor-os-0.6.2-amd64.iso` includes the live desktop and offline installer.
- `out/SHA256SUMS` contains its checksum and `out/packages.txt` records the installed package versions.
- Debian mirrors change over time. Rebuilds may produce a different hash. The published image is unsigned.

### Checking Garrett before release

The assembler reads the finished ISO and compares the bundled files with a fresh copy of the latest verified Linux package. An unavailable release, an invalid signature, a stale cache or a version change stops the build. Allow about 1.5 GB of temporary space for this check. For a preview or repack, start with a disposable image tree named `root`, omit the old `opt/agent-garrett`, `usr/share/applications/agent-garrett.desktop` and `usr/local/bin/garrett` entries during extraction, then run `bash "$src/install-garrett.sh" root` before compression. Here `$src` is the absolute path of this checkout.

Use `python3 -I -B tools/garrett_release.py verify path/to/image.iso` to check a candidate without publishing. This compares against the current stable release, so old images are expected to fail when Garrett advances. The version and signed archive digest used at build time are recorded in `/opt/agent-garrett/release.sha256`.

For a public release, stage the ISO, SHA256SUMS, source files and notes in a GitHub release draft with its matching tag and commit. Check the publishing account and boot the candidate. Use `python3 -I -B tools/publish_iso.py DRAFT_ID path/to/image.iso` with the authenticated GitHub CLI. This command publishes the draft as latest only after matching the uploaded ISO and checksum to the local image and running the Garrett check again. If Garrett has advanced, rebuild and retest before publication.

### Trying a build

To try a build with QEMU and KVM, install `qemu-system-x86` on the build host and run the following as a normal user. This example creates a networked VM without a hard disk. It will contact Tor and participate in public discovery.

```bash
qemu-system-x86_64 -enable-kvm -cpu host -m 3072 -smp 3 -vga virtio \
  -nic user,model=virtio-net-pci -boot d \
  -cdrom out/meshtor-os-0.6.2-amd64.iso
```

For one desktop at native size, use `python3 tools/live_pair.py --single out/meshtor-os-0.6.2-amd64.iso`. When the ISO lives on a Windows drive under `/mnt`, the helper makes a temporary Linux copy and verifies the copy against the original. Allow space for one ISO in `/tmp`. The copy is removed at normal exit. This check cannot authenticate the original.

**Settings → Graphics** reports the session's rendering mode. To test a host with working QEMU GTK GL and VirGL support, add `--virgl` to the helper command. This enables 3D at both ends. The default 2D path measured lower input latency on our WSLg test system. Use `MESHTOR_SOFTWARE_RENDERING=1 web` in the guest to diagnose browser rendering problems.

For two side-by-side live VMs on Linux or WSLg, install QEMU with GTK support, `x11-utils` and `x11-xserver-utils` on the host. From an X11 session with access to KVM, run `python3 tools/live_pair.py out/meshtor-os-0.6.2-amd64.iso`. Each guest gets 3 GiB, three virtual CPUs, a VirtIO display, its own network and no disk. The helper sizes both GTK surfaces via X11. On WSLg, keep layout changes on that side to avoid a stale Windows mirror. If needed, run `python3 tools/live_pair.py --arrange PID1 PID2` with the two printed Linux process IDs to restore their layout without rebooting.

Use `-nic none` in place of the networking option for an offline trial. To try the installer, add a **new, empty** virtual disk to this example. Run `qemu-img create -f qcow2 meshtor-test.qcow2 24G` in a fresh directory and add `-drive file=meshtor-test.qcow2,format=qcow2,if=virtio` to QEMU. Select the installer from the ISO. After setup powers off, remove the `-cdrom` argument and change `-boot d` to `-boot c`. Keep the same virtual disk. Physical storage and Wi-Fi hardware remain untested.

### Updating Agent Garrett

In a regular **MeshTor Web** tab, open [Agent Garrett downloads](https://gary23w.github.io/agent-garrett/) and click **Upgrade Garrett on MeshTor OS**. You can also use **Upgrade Agent Garrett** in the MeshTor OS section. Wait for **Done**. An open app can finish its work. The launcher uses the updated version the next time you open Garrett.

The original 0.6.0 ISO predates the button. On an encrypted installation from that image, the owner can [enable upgrades once](https://gary23w.github.io/agent-garrett/meshtor.html#setup). The setup package checks for the original browser and launcher before adding support. Restart MeshTor Web afterward. MeshTor OS 0.6.1 and later include the updater. Skip this setup on those versions.

To rebuild the older setup ZIP, use the [0.6.0 compatibility source](https://github.com/gary23w/meshtor/tree/c07d38b93d8bdd8c6c3b0f98fe5afbcade5ce382) and run `python3 tools/garrett_setup.py --build meshtor-setup.zip` there. It retains the browser interface used by the original account window.

Each upgrade uses the signed Agent Garrett APT repository through MeshTor and checks the new executable before switching versions. The app files live under `~/.local/share/meshtor/garrett` for each Linux user. The existing profile, proxy settings and desktop permissions stay in effect. Updates in a live session last until shutdown. This updates only Agent Garrett.

### Updating a system

**Moving to MeshTor OS 0.6.2** requires new boot media. If you already use 0.6.1, [update Garrett with one click](#updating-agent-garrett) to get the same app without reinstalling the OS. If you only want to update Garrett on an installed 0.6.0 system, use the [one-time setup](#updating-agent-garrett) above and keep your current installation. There is no in-place OS upgrade. The browser, portal and gateway ship together. Copying the browser alone leaves it without its private connection service.

**Live sessions** disappear at shutdown. Save anything you need to encrypted storage first. Download the ISO and SHA256SUMS from the same release. Verify the hash, write the ISO to fresh media and boot it. Keep the previous working image until you have tested the new one. You may need to enter Wi-Fi settings again. Booting the live OS does not change a standalone MeshTor installation.

**Installed systems** can update Debian packages through MeshTor with `sudo apt update` and `sudo apt upgrade`. Reboot after kernel updates. MeshTor-specific programs and policy files come from the image and have no automatic update channel. Debian package updates alone will not upgrade an older installation to 0.6.2. Make a verified encrypted backup of your files, settings, saved network keys and invitations. Try 0.6.2 live before reinstalling. **Running the installer again erases the entire selected disk.**

## What we tested

### Release 0.6.2 checks

All 138 Python tests passed. A fresh live VM launched Agent Garrett 1.1.79 directly from the image. Both the desktop process and the command-line launcher used the bundled version. Over Tor, the first click on the download page reported that Garrett was already up to date. The release check rejected the earlier 0.6.1 image and an invalid cached package. Testing did not include a new encrypted installation or physical hardware.

### Release 0.6.1 checks

A fresh live VM connected over Tor and upgraded Agent Garrett from 1.1.78 to 1.1.79 with one click. A launcher window that was already open picked up the new version. Both the running application and the command-line version check confirmed 1.1.79. The second upgrade button reported that Garrett was already up to date. Both sign-in entry points displayed the standard page. Testing stopped before credentials or codes were entered. A fresh encrypted installation and physical hardware remain untested for this release.

### Release 0.6.0 checks

The [Edge test report](docs/edge-preview.md) covers the 0.6.0 ISO and the disposable guests used for live Tor trials. All 376 Rust tests and 115 Python tests passed. In the main six-guest run all 36 pages became readable and 31 finished loading. Five Debian onion visits remained incomplete. Some additional trials timed out or failed to find peers. In two guests the Garrett sign-in form rendered over Tor. We tested callbacks with local fixtures and left hosted account sign-in unverified. Physical devices and a fresh encrypted installation still need testing on this version.

### Release 0.5.0 checks

The local suite passed 368 Rust tests and 38 Python tests. Both clean 0.5.0 guests automatically connected to each other. A separate private-page test timed out after 220 seconds and passed on a fresh retry. The [two-VM test report](docs/web-privacy-preview.md) covers live Tor checks, HTTPS and onion timings, memory, the scripts setting, storage reset, redirect behavior and route revocation. The test probes stay outside the user image.

### Release 0.4.0 checks

- The Linux release suite passed 364 Rust tests and 26 Python tests. Run `python3 -B -m unittest discover -s tests` with Python 3.11+ and the cryptography package (41 or newer). Checks include invalid signatures, stale responses, passphrases, expiry, local-origin checks, zone isolation and storage permissions.
- Two isolated nodes on live Tor discovered a signed, locked listing and joined with the correct passphrase. An incorrect passphrase failed. The visitor received the verified front page and a changed device reading. Leaving removed the private name. No listing appeared in public chat. This run took 93 seconds including a 30-second stagger between host and visitor. Repeat with `python3 -B tests/live_internets.py --live-tor out/bin/live`. Use `--offline` for the isolated loopback test.
- A second Internet test on Tor finished in 132 seconds. We held a SOCKS handshake open and checked that changing Internets closed it. Ending the local page service removed its private DNS answers and blocked public resolution.
- A separate live Tor run verified DNS over UDP and TCP, HTTPS through SOCKS5 and CONNECT, two-way chat, peer removal and automatic discovery by a third fresh process. Tests used randomly named discovery groups.
- In a three-node chat run, the private group connected by 116 seconds and passed its message checks. The Global group did not form every direct link within the following 220-second discovery window. Repeating the test from fresh identities succeeded. The private group formed by 69 seconds, Global messages passed by 99 seconds, and the two private peers remaining after the host left transferred 32,000 bytes by 101 seconds. These results describe Chat. Serving signed Internet pages still requires the owner. To repeat, run `python3 -B tests/live_social.py --live-tor out/bin/live`.
- The ISO booted in QEMU/KVM. Firefox opened the Global directory on a UEFI guest. Two offline guests with only a virtual cable assigned their own IPv4 addresses without a router. One created Greenhouse and published a sample temperature with `mesh-page`. Its visitor verified the signature and reopened Firefox on `air.mesh` after selecting it as the start page.
- In a private-only VM, the browser loaded a public HTTPS page through Tor. Reloading it after entering an unlisted Internet with public access off failed. The page loaded again after leaving. Firefox can show a generic secure connection error while web access is blocked. Never bypass security warnings.
- On a disposable virtual disk we installed with **Offline LAN**, removed the ISO, unlocked the disk and logged in. We saved an owner profile, custom welcome, theme and `pump.mesh`. After shutdown and another unlock and login, choosing that profile restored the same owner ID, theme, page and offline mode. Physical hardware and independent security review remain outstanding.

![A saved Orchard Internet restored after reboot with its sky theme and pump page](docs/orchard.png)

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

The **Boot diagnostics** menu entry writes local checks to the serial console. The optional `meshtor.qa` kernel argument with that entry enables a [network test](rootfs/usr/local/lib/meshtor/test-boot) against `example.com` and temporarily stops and restarts the gateway. Normal startup runs neither diagnostic. For a separate live Tor peer test on the build host, use `python3 tests/live_peers.py --live-tor out/bin/live`. It needs Linux, available loopback ports, space in `/dev/shm` and Internet access. It uses a fresh discovery label, makes DNS and HTTPS requests to `example.com` and removes its test state on exit.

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

The [release](https://github.com/gary23w/meshtor/releases/tag/v0.6.2) includes the OS and MeshTor code in GitHub's source archives. [sources.tsv](https://github.com/gary23w/meshtor/releases/download/v0.6.2/sources.tsv) maps installed packages to sources and lists each source file's SHA-256. [SOURCE-SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.6.2/SOURCE-SHA256SUMS) covers the source archives, the source map and the installed package manifest.

The Debian source archives are [desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar), [browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar), [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar), [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) and [fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar). MeshTor OS 0.6.2 includes the [Agent Garrett 1.1.79 Linux x86-64 archive](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.79). The [build tool](tools/garrett_release.py) resolves the stable version for each new image.

Extract the archive containing the package and use `dpkg-source -x` with its .dsc file. The [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar) contain the Rust dependencies for the Linux target. Verify individual crates against [Cargo.lock](vendor/meshtor/Cargo.lock).
