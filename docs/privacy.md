# Privacy and network modes

[All guides](README.md) · [Download MeshTor OS](../README.md)

> **Privacy depends on the mode you choose.** The default boot joins Global. Switching Internets leaves Global discovery running. For private participation only, select **Private networks only** at boot. For local cable or LAN use, select **Offline peers on a local network**. LAN peers see your local address. No mode guarantees anonymity.

> **Public chat has an open audience.** The connection to each peer is encrypted. Anyone running a compatible client can become a recipient and save what you send. Keep names, passwords, private room details and sensitive conversations out of public chat.
>
> **This release has no independent security audit.** The ISO is unsigned. Web uses WebKitGTK and keeps each site session in its own Tor isolation groups. For high-risk browsing, read the [Tor Project's warning about other browsers](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/) before relying on this system.

[Browser permissions and privacy](desktop.md#privacy-in-web) · [Disk encryption](installation.md#what-disk-encryption-covers)

## Peer connections

All peer links in 0.7.4 use [encrypted fixed-size records and per-record key updates](tfc.md). Standard sends on demand and exposes activity timing. **Settings → Config → TFC mode** adds a fixed outgoing schedule, including cover while idle. Incoming timing depends on the sender. Web and public DNS still follow the active Internet's gateway settings. Only the offline file transfer roles handle handoff keys on MeshTor OS. A public audience can read a public post even when each connection is protected.

## Agent Garrett in MeshTor OS

The [desktop launcher](../rootfs/usr/local/lib/meshtor/garrett_host.py) checks for the MeshTor firewall before starting Garrett. It gives the app a local SOCKS proxy with remote name resolution. Only the loopback names and addresses used on this computer bypass that proxy. The [network firewall](../rootfs/etc/nftables.conf) drops direct Internet connections from the desktop user, including processes that ignore proxy settings. Only the MeshTor services can make outbound Internet TCP connections. If Tor stops, the firewall stays in place. A pending chat request may resume when Tor reconnects.

The [private sign-in window](desktop.md#open-agent-garrett) accepts the app’s connection request and Garrett’s own key and plan forms. It disables page scripts and third-party frames. A local editing helper supports copying keys and pasting to confirm. The app receives a one-time reply through loopback. Signing in links activity to the account, and hosted requests send prompts and tool results to the service. A phone used for Stripe checkout has its own connection.

These controls apply inside MeshTor OS. They depend on the trusted operating system and its firewall. They do not protect a compromised host or a system whose administrator has removed the rules. For sensitive sessions, use a trusted machine and keep desktop control off unless you need it.

## How it connects

[How the mesh grows](../README.md#how-the-peers-meet) · [Set up an invitation-only Internet](networks.md#start-an-internet) · [Mail privacy](#mail-and-identity)

In a Tor boot, MeshTor starts separate paths for peer traffic, browsing and name resolution.

```text
Internet page   Browser → loopback viewer → private MeshTor connection → owner
Public chat     Chat → local MeshTor → direct peer → additional peers over Tor
Private room    Chat → isolated network → individual Noise links over Tor → members
Public website  Browser → local MeshTor SOCKS5 → Tor circuit → exit → HTTPS site
Onion website   Browser → local MeshTor SOCKS5 → Tor rendezvous → onion site
DNS tool        System resolver → local MeshTor DNS → Tor resolve request
```

A **direct peer** is one MeshTor link away. In the two Tor modes, Tor still carries the connection. The two computers do not open a direct Internet socket to each other's home address. Onion connections meet inside Tor without a public Internet exit. [Tor's onion service overview](https://community.torproject.org/onion-services/overview/)

Both ends make outbound connections. This handles NAT traversal without a forwarded router port. Conventional direct UDP hole punching would expose IP endpoints to the other party. MeshTor keeps the connection inside Tor. [Tor onion services and NAT](https://community.torproject.org/onion-services/overview/) · [Tor SOCKS support](https://spec.torproject.org/socks-extensions.html)

### Mail and identity

The **Proton Mail** shortcut opens [Proton’s onion site](https://proton.me/tor) in MeshTor Web. The Mail app never handles your Proton credentials or messages. Sign out there when you finish. Closing Mail leaves the Web session open.

For native inboxes, [Mail](desktop.md#mail) uses a separate HTTPS route to each mailbox provider through the selected Internet’s Tor gateway. Requests stop when web access goes away. Reopen Mail after switching Internets. Tor protects the network path. Providers still receive your account details, addresses and message contents, and recipients can keep copies. Ordinary email has no automatic end-to-end encryption here. Signing in can connect separate sessions to the same person.

The app keeps messages and credentials in memory during use. Closing an inbox ends its local session. It does not cancel the account or erase mail held by the provider. Copies on the clipboard may remain accessible to other apps. Anyone who knows a Guerrilla Mail inbox name may be able to read its mail. Avoid temporary mail for private correspondence and account recovery.

### Automatic peer discovery

1. The service starts the embedded Arti Tor client. It creates an onion service for this session, generates a MeshTor key pair and opens the local gateway. No remote user has to be online for this step.
2. Every standard boot uses the same public network label, `official-v1`. It derives two daily onion addresses for introductions. Lookups run independently. A participant waits for a failed lookup before volunteering for that address. This gives an existing volunteer a chance to answer before another peer starts serving the same address. The first contact queued for dialing can delay a new volunteer announcement by up to five seconds. An isolated node can switch its volunteer role once after 28 to 37 seconds and a failed lookup of the other slot. The extra 18 seconds keeps the first introduction available through the other lookup’s timeout. A collision can take longer to resolve. A client that still has no neighbors can use a new Tor isolation group on the third scheduled lookup of each slot, once per slot. This can help if a cached introduction keeps returning the same unusable address. It adds no timer or permanent directory.
3. An introduction returns **one onion address**. The caller opens a separate onion connection to that address and completes a Noise handshake. The introduction service handles no chat lines, browser requests or private room passwords.
4. The endpoint with the lower mesh address confirms just one authenticated link if both ends dial at once. An authenticated Global link can carry its first neighbor list alongside the capability messages. Local apps learn of a new peer or capability immediately. Later neighbor changes can trigger a contact update after 250 milliseconds, with a follow-up after about seven seconds when multiple neighbors are present. The usual interval is 45 seconds. A new Global link can retain up to three early suggestions for a single reverse connection attempt per suggestion after 3.8 seconds if the preferred direction has not connected. The existing rate limits apply. A suggested address has to match the identity learned in the new handshake when an expected mesh address is supplied. Each node keeps at most eight direct neighbors. Lost links time out. Discovery retries more often when alone.

There is no permanent MeshTor hub or official operator approving members. There **are** shared starting points, and Tor itself has its own network infrastructure. The discovery keys are deliberately derivable by anyone. A stranger can answer first, supply their own address, crowd out honest peers, record contacts or divide the network into separate groups. Simultaneous volunteers can collide. Daily rotation changes the introduction addresses. It gives no proof of who answered.

**When the Internet connection returns**, the Global service can try up to two recent direct neighbors while normal discovery runs. After a confirmed route recovery, it hands their mesh and onion addresses to the restarting service in a single owner-only file under `/run/meshtor/private`. This directory is temporary and specific to the current boot. The service removes the file as it reads it, before starting Tor, and ignores data more than 30 seconds old or for a different session. No chat, private-room contact, invitation, or website is included. Private-only and offline boots skip this step.

These addresses are suggestions. A new encrypted link must authenticate the expected peer. The same connection limits apply, with one more pass after 18 seconds only if the computer is still alone. A returning neighbor can recognize your existing session. Setup and recovery can create new Tor circuits. The schedule for an idle, established link stays the same.

Your session onion address and mesh address can spread beyond your immediate neighbors. An observer who joins can associate those pseudonyms with a time and a set of contacts. Reconnecting can take minutes or fail entirely. In one repeat test, a new node still had no connection after four minutes. If the peer count stays at zero, keep the session open for retries. You can continue to browse with a ready Tor gateway.

### How Global chooses a connection

Global compares the direct neighbors you already have. Two compatible peers exchange a short random challenge and echo over their existing encrypted link. Each computer times its own challenges. A neighbor can see those checks and their timing. The results stay in memory on your device for the life of the link. Private rooms and offline links skip the checks.

Checks start at connection time and run about every six seconds on active links or every 24 seconds on idle links. Only one challenge per direction can be outstanding. A late reply or a backed-up send queue moves work to other eligible peers. A consistently slow link can prompt one extra introduction beyond the usual four, still within the eight-neighbor cap. A probe unanswered for about 18 seconds can close the link. Older peers can still connect without the new checks.

For public posts and approved listings, Global first tries a responsive relay and can use a second route to reach more people. Replies favor a working path back to the thread. Ordinary public chat still goes to all direct neighbors. Direct messages and invitations stay addressed to the person you chose. [Global downloads](global-pages.md#how-global-switches-providers) can change suppliers only when someone else offers the same signed copy.

### How Global handles a slow website

With **Global** selected, open an ordinary HTTPS site in **Web**. The [gateway](../src/gateway.rs) watches how long encrypted replies take and how fast data arrives. It uses the connections you actually open. It sends no extra requests to benchmark the site. A slow connection can move the next connection for that tab and site to a different Tor circuit, including permitted image and media requests. This works with zero peers.

The [selection logic](../src/circuits.rs) watches for roughly three seconds without a reply after sending data or two consecutive slow seconds during a download. It ignores idle connections and isolated dips. A stalled setup can get one sequential retry on another circuit before Web sends any data. Two Tor isolation groups are available per public site session. A clearly worse trial can switch back. A 20-second quiet period limits repeated changes. Private profiles, onion services, the dedicated account window and command-line proxies keep their own existing routing.

Existing [Tor streams](https://spec.torproject.org/tor-spec/opening-streams.html) stay on their original circuit. A video or page using one persistent connection may see no change until the site opens another. MeshTor never resends a form or restarts a download to force a switch. The new circuit may be slower, and the site may see a different exit address, require another sign-in or associate both exits with your session. A circuit change does not change your cookies or identity.

In [MeshTor OS 0.7.0](web-surfing.md), if several HTTPS connections fail together during setup, up to six can use the same replacement group. Each connection can retry once before Web receives a socket. An explicit refusal still stops the attempt. A Global onion download can also signal local bandwidth demand after 64 KiB. It keeps its onion route. This signal does not change the dedicated account connection or any private Internet.

MeshTor OS 0.7.4 blocks file downloads in Web and keeps [script permissions](desktop.md#privacy-in-web) off by default. The browser still processes page content and allowed resources, including images. A malicious site could exploit an engine defect or trick someone into revealing sensitive information. Keep WebKitGTK and system libraries current. [Debian tracks WebKitGTK security updates](https://security-tracker.debian.org/tracker/source-package/webkit2gtk).

Web can keep a live page in memory for Back and Forward within an ordinary site session. It may contain unfinished text. The dedicated account window, Garrett and Cloudflare dashboard hosts, managed tabs, text mode, script-disabled views and public asset packs do not opt in. A non-GET response, a URL rejected by the tab history checks, a non-200 status, `no-store` or `no-cache` turns restoration off for the rest of that view. Closing the site releases the view. The separate address history can still hold eligible URLs as described in [Back, Forward and Home](desktop.md#back-forward-and-home).

The gateway shares one temporary bandwidth hint with the local Global download scheduler. [Peer transfers](global-pages.md#how-global-switches-providers) make room for the browser. When at least two neighbors and at least half of all neighbors have slow links or crowded send queues, the browser allows one extra second to see if easing the load helps. No peer receives your URL, browser measurements or circuit choice. Peers can observe changes in the timing of their own transfers. Closing the site clears its route preferences. Changing Internets clears the shared hint.

### Does a larger mesh make the web faster?

Open **Discover → Global pages** to publish signed public text and an optional image, or get a page from up to three direct providers at a time. Each provider contacted can see your request. Serving a copy requires a separate choice. See [how it works](global-pages.md) and [live Tor measurements](global-scaling.md).

Participating websites can also [offer public assets on Global](site-images.md). Choose **Get assets** for a single copy. **Subscribe** requests updates for up to an hour, even with the browser closed. Providers can associate requests with a pack, time and mesh identity. Publishing with updates enabled links those revisions by a short-lived signing key. Check the full origin before using the pack. The live site must approve the exact files and can detect their use. Ordinary address-bar visits never ask peers for assets. See the [first-visit tests](first-visit-live.md).

Ordinary web traffic uses your own MeshTor Tor client. Other people's machines never serve as your public web exits in this configuration. A new neighbor adds someone to talk to. It doesn't add their bandwidth to your web download.

Global can prepare unused Tor circuits for HTTPS without choosing or contacting a destination. It pauses redundant introduction lookups as authenticated neighbors arrive. The trigger is the number of neighbors. No browser activity is sent to discovery. When you explicitly request public files, a local estimate of each provider's verified block turnaround helps choose which provider to ask next. This estimate stays in RAM for up to 90 seconds after a sample, has no site or file identifier, and is dropped when the peer leaves or you switch Internets. The [live measurements](ordinary-first-live.md) separate normal website visits from these pack downloads.

The separate private mesh engine can send traffic to a service behind another peer, compare available paths and reuse eligible web resources locally. Every additional mesh hop can also add latency. See the [measured first page loads](testing.md#measured-first-page-loads) before assuming a speedup.

## What is encrypted

### Peer to peer

**A direct Tor link** uses `Noise_XXpsk3_25519_ChaChaPoly_BLAKE2s` inside a Tor onion connection. Each side contributes fresh handshake material. X25519 establishes shared secrets, ChaCha20-Poly1305 encrypts and authenticates frames, and BLAKE2s hashes the handshake transcript. The responder sends an encrypted confirmation that the initiator checks before application traffic starts. Invalid authentication tags cause the frame to fail. The public network value alone is insufficient to derive a pair's session keys from captured traffic. [Noise protocol specification](https://noiseprotocol.org/noise.html) · [Handshake code](../vendor/meshtor/src/crypto.rs) · [Link setup](../vendor/meshtor/src/tor_transport.rs)

**What the key proves depends on the mode.** The automatic mesh derives its shared value from public inputs, including an empty password. It distinguishes the network but grants no exclusive membership. You learn that the peer controls a key for this connection. You still don't know the person's identity. The full mesh address derives from the public key and network using BLAKE3. The short label in Chat shows only five bytes of that address. Never use it to verify a person. [Identity code](../vendor/meshtor/src/identity.rs) · [Live network code](../src/live.rs)

**Public Chat** sends an encrypted copy to each current neighbor. Peers can read, save and pass public lines to others. Upgraded peers automatically forward short-lived signed posts, replies and owner-approved public listings through a limited selection of other peers, even if Chat is closed. Encryption protects each link. Every relay can see the public content. The temporary signing key lets recipients associate posts during a session. A display name alone tells you nothing about the sender's identity.

There is no global transcript, offline mailbox, delivery receipt or catch-up when someone joins. Busy or disconnected peers can miss messages. Keep each line within 480 UTF-8 bytes. Direct messages go only to the chosen neighbor. MeshTor excludes direct messages and private rooms from public forwarding. A recipient can still copy their contents.

**Classic hosted chatrooms** use a separate ID and password. Host a room with `room` and share the connection details over an authenticated private channel. Use `chat - -` to join via hidden prompts. Password-protected networks derive a 32-byte key with Argon2id, a network-specific salt, 64 MiB of memory, three passes and four lanes. Use strong, unique credentials. The room host processes the messages and other room members can read what is shared. A password limits admission. A room member can still use someone else’s nickname.

### When a private mesh route has an intermediate node

The bundled engine distinguishes single-link `Data` frames from forwardable `Routed` frames. For a routed session the two endpoints perform an **additional** `Noise_XX_25519_ChaChaPoly_BLAKE2s` exchange and check that the remote key derives the expected mesh address. Application bytes wait until the session is established. The receiver checks authenticated packet numbers against a 1,024-entry replay window.

A mesh relay removes its outer link protection to route the packet. The inner payload stays encrypted to the destination. The relay can see routing addresses, hop budget, sizes, direction and timing. It can delay or discard packets. The destination can read the delivered content. This protection depends on choosing the right destination address in the first place. Verify sensitive addresses independently. [Endpoint code](../vendor/meshtor/src/endpoint.rs) · [Forwarding code](../vendor/meshtor/src/forward.rs)

This routed mode applies to private mesh traffic. Public Chat forwards signed messages at the application layer. The default browser uses the local Tor gateway.

### Browser, proxies and DNS

| Local listener | How to use it | What travels through it |
| --- | --- | --- |
| `127.0.0.1:9150` | SOCKS5 with remote names, e.g. `socks5h://127.0.0.1:9150` | Domain-name TCP connections to ports 80 and 443 for APT and other apps. |
| Temporary loopback port | Web | One isolation group per open site session, revoked when its control socket closes. |
| `127.0.0.1:8118` | HTTP proxy for HTTPS using `CONNECT` | A tunnel to a named host on port 80 or 443. The application performs TLS. |
| `127.0.0.1:53` | System DNS over UDP or TCP | A single A or AAAA question. The gateway sends the name through Arti and constructs a local reply. |

The local DNS and web gateway listeners bind only to loopback and trust local clients. Applications on the same desktop can use them. Local proxy requests and local DNS questions can contain plain hostnames. The SOCKS, CONNECT and resolver paths use separate Arti isolation groups. Apps using the same listener can share circuits. Web has separate short-lived listeners. Its site sessions can share Tor bootstrap state and guards while using separate circuits. The listeners trust processes on the same machine. Do not run untrusted software alongside sensitive sessions.

Use hostnames with the proxies. They reject literal IP destinations and unsupported ports. DNS refuses `.onion` names. Pass the full onion hostname to SOCKS instead. The resolver does not send your original DNS packet or its extensions to the LAN. For public names, a Tor exit and its resolver can learn the name and return an incorrect answer. A DNS result alone does not authenticate a website. [Gateway code](../src/gateway.rs)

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

The [firewall](../rootfs/etc/nftables.conf) defaults to dropping input, output and forwarded packets. [NetworkManager waits for the firewall](../rootfs/etc/systemd/system/NetworkManager.service.d/guard.conf). Loopback traffic, incoming replies and IPv4 address setup via DHCP are allowed. The image disables host IPv6 and IP forwarding. MeshTor's internal IPv6-shaped addresses stay inside its protocol.

In the Tor boot modes, only two locked service accounts can initiate non-loopback IPv4 TCP connections under these rules. The rules block several local address ranges and TCP DNS ports 53 and 853. Ordinary desktop apps get no general outbound socket access. NetworkManager ignores DHCP DNS and requests a randomized MAC where supported. Wi-Fi association, local link traffic and DHCP necessarily happen outside Tor.

- [`meshtor.service`](../rootfs/etc/systemd/system/meshtor.service) runs the public mesh and web gateway as `meshnet`. If it stops, its browser proxies and DNS listener disappear. An ordinary application can still open its own loopback socket, but it cannot use that to open an external connection directly. The firewall stays active.
- [`mesh-tools.service`](../rootfs/etc/systemd/system/mesh-tools.service) runs selected private mesh commands separately as `meshcli`. The [terminal wrapper](../rootfs/usr/local/bin/meshtor) checks the caller, allowed arguments and terminal handles. These commands can still establish their own Tor sessions when the public gateway is down. Disconnect the adapter to stop all network activity.

The firewall trusts the **account** opening a socket. It cannot tell whether the bytes are Tor. A compromised service, privileged process, kernel or modified image could defeat the policy. Local apps also share one `user` account and X11 desktop. Don't run untrusted applications or leave the unlocked session unattended.

### What remains after shutdown

If you install Firefox ESR, the bundled [Firefox policy](../rootfs/etc/firefox/policies/policies.json) sets private browsing, HTTPS-only mode, remote SOCKS DNS and resistance to fingerprinting. It disables direct proxy fallback, DNS over HTTPS, WebRTC, HTTP/3, telemetry and several background requests. Some sites will fail. Firefox ESR differs from Tor Browser in its fingerprint and isolation protections. Private browsing still lets sites identify you during the session.

Live boot requests a temporary overlay, no persistence, no swap and no hibernation. Service data lives under `/run`, the system journal is volatile, and the two service units discard standard output and error. The public chat daemon has bounded in-memory queues and writes no transcript. Visible messages, terminal scrollback, Wi-Fi credentials, browser state and Tor keys may remain accessible during the session. Changing an introduction address does not erase that data.

Powering off discards the normal live session. It cannot retract messages, erase remote logs or clear copies made by a VM snapshot, host swap, external disk, screenshot or a recipient. Live mode has no persistence. Files you deliberately export need their own protection.

An installed system retains user files, app data, system settings, passwords for saved Wi-Fi connections and potentially identifying metadata such as file histories and a stable machine ID on encrypted storage. The journal remains volatile. Apps can also create their own logs and cache files. A private browser window can still leave downloaded files. Reusing an account, private group code or browser profile can link sessions. Use the live option when you want a fresh desktop.
