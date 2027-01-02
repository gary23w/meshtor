![MeshTor OS](docs/meshtor-banner.png)

# <img src="docs/meshtor.png" width="48" height="48" align="absmiddle" alt=""> MeshTor OS

[![Join the Agent Garrett Discord](https://img.shields.io/badge/Discord-Join%20Agent%20Garrett-5865F2?logo=discord&logoColor=white)](https://discord.gg/UkYYtJtE49)

MeshTor OS is brought to you by the [Fuck Data Brokers community](https://agent.garrettstimpson.ca/discord).

**Browse, chat and host your own Internet over Tor.** Boot MeshTor OS from a USB drive and connect to Wi-Fi or Ethernet. The default **Global** mode routes web traffic, mail, public DNS lookups and peer-to-peer connections through Tor. The [firewall](docs/privacy.md#what-keeps-ordinary-apps-offline) blocks desktop apps from connecting directly to the Internet, even if Tor drops.

Global finds peers automatically and [uses connection quality](docs/privacy.md#how-global-chooses-a-connection) to choose relays and page providers. You can browse as soon as **TOR READY** appears, even with zero peers. No MeshTor account, subscription or router setup required. [See the seven-client test on the public mesh](#live-test-on-the-public-mesh).

**[Download MeshTor OS 0.7.3 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.7.3/meshtor-os-0.7.3-amd64.iso)** · [Verify the download](docs/installation.md#verify-the-download) · [Release notes](https://github.com/gary23w/meshtor/releases/tag/v0.7.3) · [Demos and designs](docs/demos.md)

**Your Linux desktop.** Press **Ctrl+L** in Web to enter an HTTPS address or a full onion address. You can [install Debian apps](docs/desktop.md#owner-access-and-apps), [start a private room](docs/networks.md#create-a-private-room-for-friends-or-family) or [publish a page](docs/global-pages.md) without renting a server.

**What websites see.** Public sites normally see a Tor exit address. Some block Tor connections. Signing in can identify you, and sites can link visits through cookies or browser fingerprints. MeshTor Web has different fingerprinting protections from Tor Browser. [See what stays private](docs/privacy.md#who-can-see-what).

[![Loom’s Start panel with Garrett, quick launch and network status in a live MeshTor OS VM](docs/loom-start.png)](docs/desktop.md)

**New in 0.7.3** · [Global](docs/privacy.md#automatic-peer-discovery) can try a return connection when the first peer takes too long to connect. [Files](docs/tfc.md#transfer-a-file) can request several parts of a transfer at once and resume after an outage if you keep both private Chat windows open. The live console fits the VM window, and [Games](docs/loom.md#play-the-original-doom-levels) can open original levels from your own Steam installation.

**Browsing in [Web](docs/desktop.md#privacy-in-web)** starts with page scripts off. Press **F10** to review permissions for the current site. Website downloads stay blocked even when you allow scripts.

**Peer compatibility.** Versions 0.7.2 and 0.7.3 use link v6. Upgrade older peers and relays together. On a fresh boot, **Standard** sends encrypted, padded peer traffic on demand. To add outgoing cover traffic, open **Settings → Config → TFC mode**. Enable it on both peers for cover in both directions. Both modes use the same mesh. [Check the bandwidth cost](docs/tfc.md#bandwidth-and-privacy).

Press **Super+G** to connect Agent Garrett with a private key. The sign-in window works without page scripts. If Tor drops, hosted requests stay offline. [See the walkthrough](docs/desktop.md#open-agent-garrett) · [Release notes](docs/release-0.7.3.md)

## Try the demos

**[Download four offline demos and the design kit (ZIP)](docs/demos/meshtor-demos-0.7.0.zip?raw=1)** · [Browse the gallery](docs/demos.md)

Extract the ZIP and open **`index.html`** in a browser. Make a postcard in **Studio**, trade prints at **Ferry Club**, switch **Design stacks** or explore **Internets**. The demos use sample data and reset on reload.

| [Breakwater](docs/demos/breakwater.png) | [Last train](docs/demos/last-train.png) | [Glasshouse](docs/demos/glasshouse.png) |
| --- | --- | --- |
| [![Lighthouse and red sail on Salt paper](docs/demos/breakwater.png)](docs/demos/breakwater.png) | [![Night train crossing a viaduct](docs/demos/last-train.png)](docs/demos/last-train.png) | [![Greenhouse on Moss paper](docs/demos/glasshouse.png)](docs/demos/glasshouse.png) |

| [Make a club front page](docs/workshop.md) | [Run Meridian Storm](docs/graphics.md#meridian-storm) |
| --- | --- |
| [![Ferry Club with a hand-drawn flag, a print challenge and a gallery](docs/demos/ferry-club.png)](docs/workshop.md) | [![Meridian Storm in the rain above a neon city](docs/demos/storm.png)](docs/graphics.md#meridian-storm) |

Boot the ISO for [themed desktops and apps](docs/demos.md#desktop-and-apps), [Meridian Rush, Vesper Patrol and Highlands](docs/arcade.md), or the [three graphics tests](docs/demos.md#games-and-graphics).

## How the peers meet

**Check your connection.** On a standard boot, Global looks for peers through rotating onion addresses and retries if you’re alone. The [peer count on Home](docs/installation.md#first-boot) shows the computers connected directly to yours. Once a peer connects, open **Chat** to exchange messages or **Web → Discover** to find Internets. Choose **Private networks only** at boot to skip Global discovery.

**Peer to peer over Tor.** A volunteer introduces two computers and steps out of the conversation. Both computers make outbound connections that [meet inside Tor](https://community.torproject.org/onion-services/overview/). They exchange no home IP addresses and need no open inbound port. MeshTor adds a [Noise handshake](docs/privacy.md#peer-to-peer) and fresh encryption keys for each link.

**How Global picks a route.** Your computer measures how quickly neighbors reply and how much data is waiting to go out. It favors responsive peers when forwarding public posts and signed listings. A reply can take a different route through a neighbor that already knows the thread.

**If a connection slows down.** Global keeps the parts of a page it has verified and can [ask another peer for the rest](docs/global-pages.md#how-global-switches-providers) when that peer offers the same signed copy. For an ordinary HTTPS site, Web can [try another Tor circuit on the next connection](docs/privacy.md#how-global-handles-a-slow-website). Existing connections stay on their original circuit. MeshTor peers never serve as your web exit.

**How much does each device carry?** With $n$ computers, connecting every pair takes $n(n-1)/2$ links. Global [limits each computer to eight neighbors](src/live.rs). Each link has two ends, so the total number of direct links is bounded by

$$L \leq \frac{n\,\min(8,n-1)}{2}.$$

At 1,000 computers that’s at most **4,000 links** across the mesh, compared with 499,500 for every pair. This bounds the number of peer connections per device. Delivery still depends on which peers are online and willing to relay.

## Live test on the public mesh

On January 1, 2027, seven clients running the **MeshTor OS 0.7.0** network service joined public Global over Tor without manual peer addresses. The median time to find another test client was **23.17 seconds**. By the end, the clients had formed **15 direct links**.

**B and E had no direct link.** E received B’s post once, and B saw E’s reply in the same thread. E also discovered B’s Internet, joined with a separate passphrase and verified the owner’s signed page and a later update. G joined about five minutes after the first client and exchanged messages with A through F before connecting to A directly.

| Delivered item | Path | Time from first send |
| --- | --- | ---: |
| Chat post | B → A → F → E | 0.958 s |
| Reply | E → A → B | 0.617 s |
| Signed Internet listing | B → D → E | 0.669 s |
| G’s first post | G → F → A | 0.580 s |
| Reply to G | A → F → G | 0.504 s |

**Connection quality.** We counted 15 decisions where a sender forwarding a new post or listing had at least two neighbors to choose from and a cost for each. Global ranked the lowest-cost neighbor first **15 times out of 15**. When we delayed the preferred page provider, MeshTor switched after **1.614 seconds** and verified all **22,320 bytes** in **2.132 seconds**, including the wait.

The clients used separate Tor connections and temporary identities on one Ubuntu host under WSL. Discovery was public, and we limited test messages to our clients. These timings describe one run. [See the measurements and test limits](docs/testing.md#public-global-test).

## Your Internet, your keys

Open **Web → Create Internet**, name your network and invite a friend. They can open your signed front page, read a sensor at `garden.mesh` or get files from you.

Leave **List on Global** off for an invitation-only Internet. MeshTor creates a random 128-bit membership secret and a separate signing key. An invitation lets a visitor join. Only the owner’s key can sign a new front page. Compare the full owner ID with your friend and send any passphrase separately. Keep your computer on that Internet while you host it. [Create your first Internet](docs/networks.md#start-an-internet) · [How the signatures work](docs/networks.md#how-access-and-signatures-work)

[![Create an Internet in Web, with an optional passphrase and public listing turned off](docs/loom-create.png)](docs/networks.md#start-an-internet)

**What stays private?** Your `.mesh` names resolve locally. New Internets start with public DNS and web access off. You can [enable both through Tor](docs/networks.md#personal-dns-and-iot-readings). Anyone who receives a public post can read and save it. For local connections without Tor, choose **Offline peers on a local network** at boot. LAN peers can see your local IP address. [Compare network modes](docs/networks.md#internets-and-devices).

## Meet Agent Garrett on Loom

Give Garrett control for a session and it can open apps, arrange windows and work in dedicated Web tabs. Leave control off when you just want to chat. You can connect a local model or sign in for hosted chat over Tor. [How desktop control works](docs/desktop.md#open-agent-garrett)

[![Garrett running on Loom with the matching mint and violet desk](docs/loom-dashboard.png)](docs/desktop.md#open-agent-garrett)

Switch themes under **Start → Settings** and watch the open desk change with the taskbar. Open either theme below for a full-size view. [See Garrett’s model settings on Loom](docs/desktop.md#choose-an-appearance).

| [Agent Garrett](docs/garrett-theme.png) | [0rcus](docs/orcus-theme.png) |
| --- | --- |
| [![Agent Garrett in monochrome](docs/garrett-theme.png)](docs/garrett-theme.png) | [![Amber highlights in 0rcus](docs/orcus-theme.png)](docs/orcus-theme.png) |

| [Browse 23 sites over Tor](docs/desktop.md#browse-onion-sites) | [Create an email address](docs/desktop.md#mail) |
| --- | --- |
| [![Web with the globe, BBC News, Hacker News and Ahmia](docs/loom-web.png)](docs/desktop.md#browse-onion-sites) | [![Mail with temporary and two-way inbox options](docs/loom-mail.png)](docs/desktop.md#mail) |

[Start a private room](docs/networks.md#create-a-private-room-for-friends-or-family) · [Publish a page](docs/global-pages.md) · [Change the desktop theme](docs/desktop.md#choose-an-appearance) · [Build the ISO](docs/build.md)

## Try it without installing

1. Mount the ISO as a virtual DVD in a VM, or write it as a disk image to a spare USB drive. **Writing the USB erases it.** The [VM launchers](docs/build.md#trying-a-build) default to 2 GiB of RAM.
2. Boot from the DVD or USB. The default **Start MeshTor OS live - Automatic global mesh** joins Global. Choose **Private networks only** to skip it.
3. Choose a private [administrator password](docs/desktop.md#owner-access-and-apps) and type it twice at the console. It lasts until shutdown.
4. Click the hat or press **Super+Space** to open Start. Connect to Wi-Fi or Ethernet. When Home shows **TOR READY**, open **Web** and [check your Tor connection](docs/installation.md#check-your-tor-connection).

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
