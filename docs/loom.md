# Make Loom your own

Open Start with the hat or **Super+Space**. Select **Customize** near the bottom of the sidebar. You can also press **Ctrl+K** inside Start and search for a font, palette or display.

## Choose an appearance

1. Try one of eight palettes. **Loom** keeps the dark violet background, **Slate** uses blue and teal, and **Salt** and **Mist** are light options.
2. Choose one of six installed typefaces, set text from 12 to 20 pixels and pick compact or comfortable spacing. Use the color pickers or enter a six-digit hex color for text and accents.
3. Look at the preview. Each custom color needs at least 4.5 to 1 contrast on the three main surfaces. A message explains how to fix a hard-to-read choice.
4. Select **Apply Loom**, or leave without applying. **Reset preview** restores default choices in the editor. Select **Apply Loom** to save them.

The **Desktop background** control in Settings has a solid theme color, Agent Garrett’s Emerald and Eclipse images and a local image importer. Installed desktops keep these preferences in your home folder. Live sessions discard changes at shutdown. A personal Loom setting never becomes a shared Internet design. Applying Loom replaces the active desktop print. App-specific prints retain their colors. Reopen apps after changing type. Websites and games set their own appearance.

## Make things larger

**Settings → Display** lists active outputs and the modes each reports. Use **Apply display** to try a timing. Confirm within 15 seconds or the previous mode returns. Use **Interface scale → Set size** to change the size of controls without changing the video signal. Start follows the monitor under the pointer when it opens. Automatic sizing uses the shorter edge to keep ultrawide and portrait layouts usable. On a small screen, the launcher limits very large scale requests and uses a scrollable icon bar.

The taskbar and window titles use one scale across the X11 session, calculated from the primary display. Different monitors can use different resolutions. A running app may need to reopen after a scale change. Use **Ctrl+K** and search for **scale** to get back to Display.

## Check privacy before sharing your screen

Open the connection summary or press **F1** inside Start. The status comes from the local MeshTor service and describes the selected network and web permission. It does not test each app or independently verify the firewall. Private boot turns off Global discovery. Local network mode reveals your LAN address to peers.

**Screen privacy** hides the peer count and route on Home, hides task names and their hover text on the taskbar, and blocks both directions of MeshTor’s VM clipboard. The Privacy page itself still shows connection details. Close it before presenting. App icons, window content, title bars and the window switcher stay visible. Use **Clear clipboard and selected text** to replace the two X11 selections. Apps and clipboard managers may retain other copies. Lock an installed machine when leaving it unattended.

## Steam for Linux

Steam setup needs web access through Tor. The default mesh protection works alongside the web gateway. LAN and offline file transfers have no public web access.

Use an installed system with several gigabytes free for Steam, plus room for games and updates. A small live session can run out of writable memory during the first update. Prefer a separate local login for games. Steam and games run as that user and can access their files.

Signing in links this session to your Steam account. Valve can associate device information and play activity with it. A Tor exit can appear in a different country. Valve prohibits using proxies to disguise your country of residence and can terminate access for doing so. Review [Valve’s privacy policy](https://store.steampowered.com/privacy_agreement/) and [section 3.A of the Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/) before signing in.

1. Choose **Games → Steam**, search Start for **Steam** or choose **Software → Steam for Linux**. With the launcher update, typing `steam` in a new terminal also starts the MeshTor launcher. Review the administrator prompt. Continuing enables i386 and Debian’s signed trixie contrib catalog. These changes remain if you stop at the second review.
2. Review the proposed packages. The optional bundle installs Debian’s Steam installer, 32-bit graphics support, Mesa Vulkan and proxy libraries for both architectures. Systems with proprietary drivers may need the vendor’s matching 32-bit libraries.
3. From **Games → Steam** the updated launcher continues after package installation. From Software, open **Games → Steam** after installing. Debian asks before unpacking Valve’s proprietary software. The launcher requests the exact archive through a dedicated MeshTor route to Valve. If the trixie beta archive request fails, it tries the same version in [Valve’s stable archive](https://repo.steampowered.com/steam/archive/stable/). Debian verifies the expected SHA-256 before unpacking. If both requests fail, you can put the exact official file named in the terminal in **~/Downloads** and retry. A local archive still needs client updates and an initial login.
4. For a game that supports offline play, complete the download, start it once while signed in, and then choose **Steam → Go Offline**. A game with a separate login or online checks may still require a connection. [Valve’s Offline Mode guide](https://help.steampowered.com/en/faqs/view/0E18-319B-E34B-B2C8)

The launcher checks that the firewall service is active and sets the standard MeshTor SOCKS and HTTPS proxies. It leaves the proxy library out of games by default. For the original TCP compatibility mode, exit Steam completely and run `MESHTOR_STEAM_PROXYCHAINS=1 steam` in a terminal. Both modes keep the same firewall. An active service alone does not verify every rule on a customized system. The normal gateway accepts domain names on ports 80 and 443. UDP, direct IP connections and other internet ports stay blocked. Valve lists additional ports for login, downloads, game traffic and Remote Play. Steam updates, sign-in, multiplayer and individual games can fail under this policy. [Valve’s port requirements](https://help.steampowered.com/en/faqs/view/2EA8-4D75-DA21-31EB) · [Debian’s Steam packaging](https://wiki.debian.org/Steam)

### Play the original DOOM levels

If you own [DOOM + DOOM II](https://store.steampowered.com/app/2280/DOOM_II/), finish installing it in Steam’s default library. Close the remaster and reopen **Games**. When the original game files are present, **Original levels · Crispy Doom** offers DOOM and DOOM II. You can also run `mesh-doom 1` or `mesh-doom 2`. The arrow keys move, Ctrl fires and Esc opens the menu.

The first launch offers to download [Crispy Doom](https://packages.debian.org/trixie/crispy-doom) and eight dependencies through MeshTor from Debian’s signed catalog. No administrator access is needed. If the system already has Crispy Doom, the launcher uses it. Otherwise, it keeps a user copy in `~/.steam/meshtor-crispy`. System updates do not update that copy. To refresh it, quit the game, move that folder aside and start again.

The local engine opens the original first level in an 800 × 600 window. It has its own saves and no Steam achievements. MeshTor includes no game data. In a 4 GiB preview the remaster stalled at its opening screen. The original DOOM level ran with the Linux engine and the same Steam download.

## Design references

Zorin reported a million downloads in just over a month for its 18 release. Downloads do not establish how many people kept using it. Its familiar layouts informed the fixed Start location and named actions. [Zorin’s launch figures](https://blog.zorin.com/2025/11/18/test-the-upgrade-from-zorin-os-17-to-18-and-celebrating-1-million-downloads-of-zorin-os-18/) · [Zorin Appearance](https://zorin.com/os/)

KDE’s reusable themes informed the local palette and font controls. GNOME separates scale from resolution and offers a timed display trial. MeshTor keeps its own 15-second guard. Qubes makes security context visible while working. Loom uses text for route and discovery status so the meaning survives palette changes. MeshTor does not provide Qubes-style VM isolation between desktop apps. [KDE Plasma](https://kde.org/announcements/plasma/6/6.6.0/) · [GNOME Displays](https://help.gnome.org/gnome-help/look-resolution.html) · [Qubes security guidance](https://www.qubes-os.org/doc/security-guidelines/)
