![MeshTor OS](docs/meshtor-banner.png)

# <img src="docs/meshtor.png" width="48" height="48" align="absmiddle" alt=""> MeshTor OS

[![Join the Agent Garrett Discord](https://img.shields.io/badge/Discord-Join%20Agent%20Garrett-5865F2?logo=discord&logoColor=white)](https://discord.gg/UkYYtJtE49)

MeshTor OS is brought to you by the [Fuck Data Brokers community](https://agent.garrettstimpson.ca/discord).

**Boot a USB drive and host your own Internet.** MeshTor OS is a Linux desktop that connects people peer to peer over Tor. Open **Web → Create Internet**, name your network and send a friend an invitation. They can open your signed front page, read a sensor at `garden.mesh` or get files from you. You need no MeshTor account, rented server, public domain or router setup.

**[Download MeshTor OS 0.7.0 for x86-64 (ISO)](https://github.com/gary23w/meshtor/releases/download/v0.7.0/meshtor-os-0.7.0-amd64.iso)** · [Verify the download](docs/installation.md#verify-the-download) · [Release notes](https://github.com/gary23w/meshtor/releases/tag/v0.7.0) · [Demos and designs](docs/demos.md)

[![Loom’s Start panel with Garrett, quick launch and network status in a live MeshTor OS VM](docs/loom-start.png)](docs/desktop.md)

**New in 0.7.0** · Open **Web** for the restored globe and Hacker News shortcut. Try [Private startup](docs/installation.md#first-boot) or [tour the desktop](docs/desktop.md). Each window has its own name and icon. Click **⇥** beside the clock to log out.

Press **Super+G** to connect Agent Garrett with a private key. The sign-in window works without page scripts. If Tor drops, hosted requests stay offline. [See the walkthrough](docs/desktop.md#open-agent-garrett) · [Release notes](docs/release-0.7.0.md)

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

On a standard boot, **Global** finds other computers through rotating onion addresses. A volunteer introduces two peers and steps out of the conversation. The peers make their own encrypted connection. Public posts and signed listings can travel beyond those immediate neighbors. For a quiet start, boot **Private networks only** to skip Global discovery.

**P2P behind a router.** Both computers make outbound connections that meet at a [rendezvous inside Tor](https://community.torproject.org/onion-services/overview/). This solves the NAT hole-punching problem without opening an inbound port or exchanging home IP addresses. The peer link stays inside Tor. MeshTor adds a [Noise handshake](docs/privacy.md#peer-to-peer) and fresh encryption keys for each link.

**How much does each device carry?** With $n$ computers, connecting every pair takes $n(n-1)/2$ links. Global [limits each computer to eight neighbors](src/live.rs). Each link has two ends, so the total number of direct links is bounded by

$$L \leq \frac{n\,\min(8,n-1)}{2}.$$

At 1,000 computers that’s at most **4,000 links** across the mesh, compared with 499,500 for every pair. This bounds the number of peer connections per device. Delivery still depends on which peers are online and willing to relay.

**How does Global handle a slow peer?** Each computer times replies from its own neighbors. If a download stalls, it can keep the blocks it verified and [request missing blocks from another provider](docs/global-pages.md#how-global-switches-providers) of the same signed page. Ordinary browsing works with zero neighbors. For a slow HTTPS site, Web can [try a different Tor circuit on the next connection](docs/privacy.md#how-global-handles-a-slow-website). MeshTor peers never serve as your web exit.

## Your Internet, your keys

Leave **List on Global** off for an invitation-only Internet. MeshTor creates a random 128-bit membership secret and a separate signing key. An invitation lets a visitor join. Only the owner’s key can sign a new front page. Compare the full owner ID with your friend and send any passphrase separately. Keep your computer on that Internet while you host it. [Create your first Internet](docs/networks.md#start-an-internet) · [How the signatures work](docs/networks.md#how-access-and-signatures-work)

[![Create an Internet in Web, with an optional passphrase and public listing turned off](docs/loom-create.png)](docs/networks.md#start-an-internet)

**What stays private?** Your `.mesh` names resolve locally. New Internets start with public DNS and web access off. When enabled, ordinary web traffic uses your own Tor gateway, even with zero peers. Your neighbors never act as your web exits. Public posts are readable by strangers, and logins can identify you. Web has different fingerprinting protections from Tor Browser. [Privacy and network modes](docs/privacy.md)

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
4. Click the hat or press **Super+Space** to open Start. Connect to Wi-Fi or Ethernet. When Home shows **TOR READY**, open **Web**. You can browse with zero peers.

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
