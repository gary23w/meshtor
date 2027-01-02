# Networks, chat and file sharing

[All guides](README.md) · [Download MeshTor OS](../README.md)

MeshTor OS is a Linux desktop for x86-64 PCs. Open **Web** to explore the Global mesh or create an Internet for your household, friends or devices. Each Internet has its own signed front page and private names. You can publish a directory listing, share a private invitation or connect two computers without an Internet connection. No MeshTor account or subscription is required.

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

![Create Internet in Loom with the passphrase fields and List on Global switch](loom-create.png)

### Find, visit and switch

Choose **List on Global** to let peers pass your signed listing across the mesh. Entries marked **Via mesh** came through other peers. Open listings allow anyone with a copy to join. Locked listings expose the title, owner key and a passphrase-protected invitation. Listings expire about 75 seconds after the owner signs them. Refreshes can follow different paths. Each computer shows a limited selection, so two people can see different directories. You can also join with an invitation from a trusted owner.

An older saved listing keeps its direct scope. To allow automatic forwarding, open **Edit front page**, enable **Let peers pass this listing across the mesh** and publish. The older one-time share option in Chat still adds only one link. Turning off listing stops new announcements. It cannot revoke invitations already received.

Use **Join** or **Join by invitation**, then wait for **Owner signature verified**. That message verifies the key in the invitation. A stranger can use any display name, so compare the full owner ID. **My Internets** switches the entire desktop's selected Internet. Switching closes its old page connection, discards the visitor's received pages and replaces the local DNS names and Tor gateway isolation groups. Open Chat windows, independent terminal tools and Global discovery have their own sessions. The gateway revokes the site route on a switch. Web closes the view when its route ends or the local page reports a change. Switching cannot erase downloads, clipboard contents, other apps or remote account activity. Close browsers before switching sensitive sessions.

Use **Settings** to choose a personal name and which page to open first. Use the sliders on Global to change its welcome message and page accent locally. On a visitor's Internet the owner's pages stay signed. A visitor can change their own starting page without changing anyone else's view. Reopen **Internets** or use the browser’s Home button to return to your selected start page. A fresh OS boot starts on its configured base page. Choose a saved Internet to reconnect or resume hosting.

**Save current profile & keys** records a profile on the encrypted installation. After saving, changes to that profile are saved automatically. **Remove saved copy** keeps the current session in memory. **Forget this Internet** leaves it and removes its local entry. Neither operation invalidates copies held by others. To exclude someone who has the membership secret, create a new Internet and share its invitation only with the intended group.

### Personal DNS and IoT readings

Use the **.mesh bar inside Internets** to open names. The top browser address bar is for websites. The [gateway](../src/gateway.rs) answers registered `.mesh` names locally over UDP and TCP with a zero-lifetime IPv4 loopback address, returns no IPv6 address, and rejects unknown private names. It refuses `.mesh` destinations on both Tor proxies. The local page viewer selects the named data. This release provides no arbitrary HTTP hosting, LAN scanning, port forwarding or public DNS registration.

User-created Internets begin with the Tor web proxies and public DNS blocked. In a Tor boot, **Settings → Allow web and public DNS through Tor** opts the local gateways back in for the current Internet. This changes access for all apps using the gateways, including APT. It cannot enable direct connections. Opening or closing a network's gateways or changing the DNS name set also ends in-flight proxy connections. The dedicated MeshTor terminal client and Chat are separate.

In an owner session, run `mesh-page` to print the selected **public owner ID**. Record that ID once when setting up your sensor. An update is refused if the desktop switches to a different Internet. Pipe one printable line into the command. Use real sensor output in place of the sample temperature.

```sh
owner=$(mesh-page)
printf '%s\n' '22.5 C' | mesh-page "$owner" air.mesh 'Air temperature'
dns air.mesh
```

Visitors request a fresh signed snapshot roughly every 10 seconds. Readings are visible to all members, who can copy them. This is a small dashboard for sharing data. Avoid using it for safety-critical controls.

![The offline preview showing the Orchard Internet’s garden.mesh reading in Loom](loom-garden.png)

*This example uses sample data. Inside Orchard, opening `garden.mesh` shows the soil moisture and the next watering time. A different Internet can use the same name for its own page.*

### Two computers without the Internet

Boot both in **Offline peers on a local network** or install with network mode **3**. Use a direct Ethernet cable, a switch or a local Wi-Fi network that permits peer communication. The offline Ethernet profile uses link-local addressing, so a router is optional. The host chooses **Create Internet → Invite** and shares its invitation and reachable address. The other user selects **Join by invitation** and supplies both. Use `ip -br -4 address` to check addresses. An offline invitation works only in offline mode. A saved LAN address may need replacing after the host changes networks.

The [offline firewall](../rootfs/etc/nftables-offline.conf) limits peer links to private and link-local IPv4 ranges and the MeshTor service. The owner listens while hosting. A joining node connects only to the literal address supplied by its user. The two endpoints use the MeshTor Noise handshake over that connection. LAN operators can observe addresses, connection timing and sizes. Ordinary network configuration such as Wi-Fi association and DHCP can also be visible. Tor chatrooms and Internet package downloads require a Tor boot.

### How access and signatures work

The owner ID is computed locally from the owner’s public key. If $K$ is the 32-byte Ed25519 public key, then $\mathrm{OwnerID} = \mathrm{first}_{128}(\mathrm{SHA256}(K))$. MeshTor shows those 128 bits as 32 hexadecimal characters. Compare all 32 with the owner through a channel you trust.

- The [page service](../rootfs/usr/local/lib/meshtor/pages.py) generates a random 128-bit membership secret and a separate Ed25519 signing key. A public listing is signed with that key. A visitor sends a fresh random challenge to request an update. The signature covers the challenge and the document. The viewer checks the expected owner's public key, document format, size and revision before displaying the data. [Ed25519 implementation](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/)
- Without a passphrase the invitation contains the membership secret. With a passphrase, scrypt derives a 32-byte key using the owner public key and a domain label as salt, with N = 65,536, r = 8 and p = 1. AES-256-GCM wraps the membership secret with a fresh 12-byte nonce and binds the mode and owner key. Unwrapping happens locally. A person who copies the invitation can try passphrases offline. Protect it even when locked. [scrypt](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/) · [AES-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/)
- Tor mode derives separate contact and link keys from the membership secret. Private links use new mesh identities. Members know the shared secret and can interfere with rendezvous or deny service. They cannot sign a new page with the owner's identity using that secret alone. Recurring owner keys, titles and membership can link visits. Unlisting cannot undo earlier publication.
- The [browser service](../rootfs/usr/local/lib/meshtor/portal.py) listens on `127.0.0.1:9173`. Requests for state and changes require a local origin, matching Host and a request token. The viewer blocks framing and third-party scripts, displays peer text as data and requests no browser caching. Local software running as you can still use this API, read the clipboard or access unlocked files. The service trusts the local desktop.
- The live session keeps profiles in memory. Saved entries on installed systems use `~/.local/share/meshtor/internets.json` with owner-only permissions. Saved data may include decrypted membership keys, signing keys, owner page contents, a LAN host address and settings. Saving grants future access without retyping the invitation passphrase. The LUKS2 volume protects those files when locked. Programs running under your account can read them while unlocked. Protect backups accordingly.

## Chat and private networks

### Find people and follow a conversation

Open **Chat** from Home or run `chat`. Public chat, threads and direct messages use the Global connections on this computer. Switching the Internet in Web leaves Global chat open. Private rooms have their own people, messages and files.

| Action | How to use it |
| --- | --- |
| Post a question | Open **Public chat** with **Alt+1**. Each new post starts a thread. Compatible peers can pass public messages on, even with their Chat windows closed. |
| Find a discussion | Open **Threads** with **Alt+2** or press **Ctrl+F**. Search by author or words in a post or reply. Toggle **Active** and **Newest**. Select a post to read or reply. Replies are public. |
| Find a person | Press **Ctrl+K**, type a name or part of a direct address and press **Enter**. Select a direct author to message them. For authors marked **via mesh**, reply in the public thread. |
| Use a public name | In **My identity**, choose an optional name for new public posts in this window. Anyone can use the same name. It does not identify or authenticate a person. |
| Return to a conversation | Press **Esc** to clear a search or go back. Drafts stay with each recipient or thread while the window is open, up to 64 recent drafts. |

### Exchange Internets

1. Open **Chat → Internets** with **Alt+3**. Filter by name or owner ID. **Create or join** opens Web. Select a listing to check the full owner ID and enter any passphrase before switching. A switch affects the entire desktop and stops any Internet you were hosting.
2. Choose **Mention in chat** to prepare a public post about a listing. Review it and press **Send**. It contains a public identifier and a title. Readers can open **View listing** if the signed listing is available to them. Mentions cannot grant access on their own.
3. While you host a newly listed Internet, MeshTor automatically renews its listing. Each recipient checks the owner's signature. Joining opens a separate connection to the owner over Tor. The intermediary can see the public listing and cannot sign page updates as the owner.
4. To invite one person, host your Internet in Web, open a direct conversation, choose **Send invite** and check their full address before confirming. They can choose **Review invite** to check the owner ID and decide whether to join. Send a passphrase separately through a trusted channel. A visitor can forward an invitation. Keep private room codes and invitations out of public posts.

The feed keeps up to 120 recent topics with the original post and 49 recent replies each. **Active** favors recent replies and gives a small boost to busy threads. A missing original fills in if it arrives later. There is no central history. The fingerprint beside a relayed name identifies a temporary signing key. Anyone can choose the same display name.

### How far a post travels

Your direct peers receive ordinary chat text for compatibility. An upgraded sender also signs a short-lived copy for forwarding. Replies prefer links used by that thread. A peer checks the signature, expiry and duplicates before forwarding. Public chat expires in transit after about a minute. Private messages, private rooms and unlisted invitations stay outside this forwarding path.

Each sender gives a post or reply 48 transmissions and a listing refresh 32, in addition to direct traffic. Each forward spends one and splits the balance between at most two peers. Paths stop at 24 links or earlier when the allowance runs out. Cooperating peers limit forwarding to five envelopes and 4 KiB of payload per second on average, with short bursts. One envelope and 1 KiB per second are reserved for discovery. An overloaded link may skip messages. These limits keep normal traffic per post independent of the size of Global. They also mean there is no guarantee a particular person will receive a post, a reply or a listing.

### Test two computers

Boot the same release in Global mode on each computer and open **Chat** on both. Wait for a connected peer in the left column. If you see several neighbors, use **My identity** on each machine and compare the full addresses over a trusted channel. A count of one alone cannot prove that the other computer is yours.

- **Public chat** can reach people beyond your direct neighbors. The desktop blocks sending while nobody is connected. If the button is disabled, wait for a link and send a fresh line.
- **Direct messages** go to one selected neighbor. The sidebar shows unread counts and recent contacts. A peer marked **left** is unavailable. A `v1` entry needs a newer image to receive direct messages. A direct message never falls back to a broadcast.
- **Queued** counts local outgoing queues that accepted the message. The sender has no proof of delivery or reading. There is no offline inbox. Chat retains up to 150 recent entries per conversation in the window, bounded to 64 conversations. Closing a window discards its local view.

### Create a private room for friends or family

1. Choose **Private network → Create a private network**. This opens a separate network with its own contacts, chat and shared files. Keep the host window open while people join.
2. Choose **Network code**. Give the code to the intended people over an authenticated private channel. The code is a secret. Never post it in public chat.
3. On another computer, choose **Private network**, enter the code and choose **Join**. The code accepts either case and optional dashes. Allow time for the onion service to become reachable. Select **Private room** to address the group, or one member for a direct message.
4. Close the room to leave. Connected members can keep talking over links they already formed. If the original host has left, one member can choose **Re-host** with the same code so newcomers have a starting point. Avoid simultaneous hosts with the same code.

The default boot keeps the global mesh running alongside private rooms. For a session with **no automatic public participation**, choose **Private networks only** in the boot menu. This starts the web gateway and local room controls without opening a public mesh onion service or looking up public introductions. **Chat** opens the private network chooser. The ordinary global peer count excludes private rooms in every mode.

![Join or create a private network in Friends](loom-friends.png)

For Chat, people on the same home Wi-Fi follow the same steps. Their connections still use Tor. There is no LAN broadcast, automatic access to home devices, or offline Wi-Fi chat. The four private connection slots are shared with Internets. An active owner or visitor uses one slot. Each member can have up to eight direct connections in a room. In a larger or partially connected room, only the sender's direct neighbors receive a group line.

### Share or host files

In a private room select the audience first, then choose **Files → Host files**. Confirm the file selection and audience. A room-wide offer is also announced to later arrivals. Selecting a single member first restricts the offer and download to that peer's full session address.

In 0.7.4, offer up to 12 regular files of up to 1 GiB each. Small snapshots share a 16 MiB memory budget. The sender reads larger files through a read-only descriptor and checks each window against its original digest. Keep the source unchanged. There is no shared drive or remote path lookup.

The recipient picks an offer and chooses **Save copy**. Files above 16 MiB need temporary space beside the destination and a filesystem that supports hard links. Keep both private Chat windows open and the source file unchanged. On 0.7.3 and later, Chat can rejoin the same private room after Internet access returns. Files resumes only with the same peer and the same offer. The three-minute stall timer pauses while the sender is offline. Reconnecting over Tor can take several minutes. Cancel the transfer to release its temporary space. The receiver checks length and SHA-256 before publishing a new file and refuses to overwrite an existing one. The digest comes from the sender and cannot establish that a file is safe. See [peer timing and transfer limits](tfc.md).

**Stop sharing** removes a hosted copy. Closing the Files panel leaves the room running. Close the room to stop all of its offers. Other members may already have saved copies. [Sharing code](../rootfs/usr/local/lib/meshtor/shelf.py)

### What the group code protects

Each new network starts with 128 random bits and a short typo checksum encoded as 29 Base32 characters. The checksum adds no secrecy. Separate BLAKE3 derivation contexts produce the rendezvous seed and the input to the network key derivation. Connections use the engine's Argon2id and Noise link protection. The group uses a separate Arti isolation group, fresh mesh identities and a private peer list. Members exchange contacts inside that network roughly every 12 seconds. The public discovery service never receives the room contact list or code.

The code is a reusable membership secret. A holder can share it, re-create the host's onion identity or impersonate a host. A room member can also run a modified client and record traffic addressed to them. The code authenticates group membership. Names remain unverified. Check addresses independently. To exclude a former member, create a new network and distribute a new code. Re-hosting the same code preserves access for previous holders. A host sees room lines addressed to it. Direct messages between two other connected members travel on their own link. All of this depends on the endpoints being trustworthy. [Network code](../src/social.rs) · [Chat client](../rootfs/usr/local/lib/meshtor/chat.py)
