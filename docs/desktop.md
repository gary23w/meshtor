# Desktop, browser and apps

[All guides](README.md) · [Desktop designs](demos.md#desktop-and-apps) · [Download MeshTor OS](../README.md)

## Tour Loom

Click the MeshTor hat at the far left of the taskbar or press **Super+Space**. Start opens above the button. The connection summary opens Privacy. Agent Garrett has keyboard focus when Start opens. Press **Super+G** to go straight there from another app. Click the hat again, press **Esc**, click outside or launch an app to close Start.

The **Log out** button beside the clock asks for confirmation. Hold **Super** and tap **F9** twice to end the desktop immediately. Save first. At the live console, sign back in as `user` with the temporary password you chose at startup.

[![Loom taskbar with individual app icons and Log out beside the clock](demos/taskbar.png)](demos.md#window-names-and-icons)

Open [Studio](studio.md) to change the desktop or design a front page. Choose [Games](arcade.md) for Meridian Rush, Vesper Patrol and Luanti.

**Home** shows the active network. **CONNECTING** means the desktop is waiting for Tor. The launcher, local files and settings work while you wait. **TOR READY** lets you browse before your first peer connects.

![The Loom Start panel with Agent Garrett, network status and app shortcuts](loom-start.png)

| Try it | Where to go |
| --- | --- |
| Host a site for friends | **Web → Create Internet**. Give it a name, keep **List on Global** off and [share an invitation](networks.md#start-an-internet). |
| Look up an onion service | **Web → Onion library**. [Search the local list](#browse-onion-sites) and check the address before connecting. |
| Start a private group | Press **4** in Home for [Friends](networks.md#create-a-private-room-for-friends-or-family). Keep the room code private. |
| Create an email address | Click the envelope on the taskbar or press **Ctrl+M** in Home to [open Mail](#mail). |
| Share a public page | Go to **Web → Discover → Global pages** and choose [Publish a page](global-pages.md). |

| [Create your own Internet](networks.md#start-an-internet) | [Invite friends into a private room](networks.md#create-a-private-room-for-friends-or-family) |
| --- | --- |
| [![Create Internet and optional passphrase in Web](loom-create.png)](networks.md#start-an-internet) | [![Friends showing Create network and Join](loom-friends.png)](networks.md#create-a-private-room-for-friends-or-family) |

## Using the desktop

Click a taskbar icon to launch an app. Each open window has a tab with its icon and title at the left edge. The middle button at the right of the title bar switches between maximized and restored sizes. **Super+Up** does the same. Press **Super+Space** to bring up Home, then **Ctrl+K** to search.

| Applications | Shortcuts |
| --- | --- |
| ![Loom application launcher with Mail, Web and local tools](loom-apps.png) | ![Keyboard shortcuts for windows, workspaces and apps](loom-shortcuts.png) |

- Set a private password at live boot. Use it for [administrator commands](#owner-access-and-apps). Choose **Sign in as user** at boot if you also want a login prompt.
- On an installed system, unlock the disk and sign in as `user`. Open **Settings → Accounts** or run `accounts` to change your password or create a standard Linux account. Choose **Settings → Sign out** to switch users. Save your work first. The live password does not unlock an encrypted install.
- The taskbar shows a single row of apps. Click the silhouette to open **Agent Garrett**. **Browse, Build and Play** are still available through Home and share the same login and network. Press **Super+Space** and open **Shortcuts** for a guide to window controls, workspaces, the launcher and Web.
- In a user-created Tor Internet, select **Publish files** to share a small static site, guides or a Debian package for one hour. Recipients select **Get verified files** and can separately enable **Share verified files**. Websites open in a restricted local reader. The Internet owner signs the collection. A signature says who published it and cannot establish that a file is safe.
- Use **Software → Shared apps** or `apps --shared` to review a package. The installer requires owner privileges and checks the exact file against a freshly authenticated Debian catalog over Tor. Installation can bring in dependencies and run privileged code.
- In Web, type search words and press Enter, then choose **Search DuckDuckGo**. The query goes to DuckDuckGo Lite on its onion service. To use its own search form, open the DuckDuckGo shortcut on a new tab. Search suggestions stay off. DuckDuckGo sees searches you send.
- [Live browser results](edge-preview.md#live-tor-results) include incomplete loads and network usage. More peers can supply shared material. Regular site requests continue through each machine’s own Tor connection.

### Open Agent Garrett

![Tool selection with desktop control and editing off](loom-control.png)

Use **Tool selection** to choose permissions for the session, **Agent Garrett** to chat and **Web · Garrett** to sign in. The optional Cloudflare sign-in window is **Web · Cloudflare**.

**Agent Garrett** can launch apps, arrange windows and work in its own Web tabs. Open it from Start or click the silhouette just to the right of Mail on the default taskbar. Desktop control and access to dedicated browser tabs are off by default. Enable control only for sessions where you want Garrett to see and operate those tabs. Editing in Neovim requires a second choice. The app also has local tools with your Linux account’s permissions. Keep personal logins separate. Hosted chat sends prompts and tool results to Garrett and can use credits. Signing in identifies you to the service.

Press **Super+G**, choose **Open Garrett**, then **Sign in with Agent Garrett**. The private window opens over MeshTor with page scripts off. Use its **Dark** or **Light** control to change the page theme. Keep the window open until the app connects.

| Light | Dark |
| --- | --- |
| [![Private sign-in with an empty key field](garrett-private.png)](garrett-private.png) | [![The same form in dark mode](garrett-private-dark.png)](garrett-private-dark.png) |

- **Already paying for Garrett?** Use your saved sign-in key. If you need a key for an existing account, use your usual dashboard outside Tor and choose **Plan & settings → Create desktop keys**. Creating a separate account won’t carry over your plan or workspace.
- **New to Garrett?** Choose **Create private keys**. Save your sign-in and recovery keys separately outside the temporary session. Use **Copy sign-in key** and **Copy recovery key**, then copy the sign-in key again and choose **Paste to confirm**. Complete setup in this window. Keep keys out of screenshots and off the host clipboard. Copy harmless text to clear the guest clipboard afterward.
- **Need a plan?** Hosted use with a private account requires an active paid plan. Choose **Review at Stripe**. Scan the payment QR code or open the payment link separately. Check the address is **checkout.stripe.com**, the merchant is Agent Garrett and the plan and price are correct. Your payment device may share its IP address and billing information with Stripe. Keep your Garrett keys on the Garrett side. After payment is confirmed, use the same sign-in key again.
- **Ready to connect?** Check the workspace, then choose **Connect** only if you initiated this request. The reply goes to the app on this computer. Close the sign-in window after it says you’re signed in. The website dashboard stays blocked for detected Tor connections.

**If Tor drops**, the app can keep working locally. Hosted calls wait or fail. A waiting request may retry when Tor returns. If the sign-in window closed or the request expired, start again from the app. **Restart sign-in** clears the temporary session and opens the original request again without resubmitting your form. If you already paid, check your subscription before trying another payment. [What the network lock covers](privacy.md#agent-garrett-in-meshtor-os)

**Share public text** inside a Tor Internet by choosing **Publish public text**. Other members can choose **Read from peers**, then **Share verified copy**. Providers can see that someone requested a copy. Recipients can keep the text and link. The owner signature identifies the publisher within this Internet. It cannot prove the linked website wrote the text.

**Check the Web toolbar.** In the hardened build, a new tab shows **Scripts off**. Images from the site can still load. JavaScript, media and third-party requests start off, and Web blocks file downloads. The published 0.7.1 image predates these changes. [Read about site permissions](#privacy-in-web).

[Getting started](installation.md#first-boot) · [Browser privacy](#privacy-in-web) · [Live tests](edge-preview.md) · [Build the ISO](build.md#build-the-iso)

### Choose an appearance

Open **Start → Customize** for [Loom colors, fonts, spacing, display sizing and screen privacy](loom.md). The default desktop uses a solid background. **Settings → Desktop background** offers Agent Garrett’s Emerald and Eclipse images and your own local files.

**Loom** is the default theme. Violet window frames and lavender icons pick up the colors of the MeshTor hat. Mint highlights the active task, current selection and primary actions. Look for the same colors in the terminal, Web and Mail.

In **Home**, press **1** for Web, **2** for Chat, **3** for Games, **4** for Friends, **5** for Files or **6** for Tools. Press **Ctrl+K** to find an app or setting.

Choose **Desktop theme** under **Settings** in Home or **Personal settings** in Web. Select **Agent Garrett** for white on black, **0rcus** for amber on charcoal, or **Loom** to return to the default. Home, the wallpaper, window borders, taskbar and Web follow the new choice. The bundled Garrett desk follows it while open and keeps your standalone Garrett preference intact. Reopen other apps to refresh their colors. Websites and third-party apps control their own designs.

![Garrett’s model settings following Loom in MeshTor OS 0.6.8](loom-garrett.png)

| Agent Garrett | 0rcus |
| --- | --- |
| [![Monochrome Settings and Garrett dashboard](garrett-theme.png)](garrett-theme.png) | [![Amber Settings and Garrett dashboard](orcus-theme.png)](orcus-theme.png) |

The choice stays in `~/.config/meshtor/appearance`. A live session discards it at shutdown. An installation keeps it on the encrypted root filesystem. The desktop choice stays local. The **Page accent** on a hosted Internet belongs to its signed page. The 0rcus design uses locally bundled [Chakra Petch](../rootfs/usr/local/share/fonts/meshtor/chakrapetch-OFL.txt) and [Rajdhani](../rootfs/usr/local/share/fonts/meshtor/rajdhani-OFL.txt).

### Display, graphics and sound

![Loom selected under Desktop theme with Display, Graphics and Sound below](loom-settings.png)

Open **Home → Settings** and choose **Display**, **Graphics** or **Sound**. You can also press **Ctrl+K** in Home and search for `resolution`, `gpu` or `volume`.

**Display** lists the active screens and the resolutions and refresh rates each one reports. Choose a screen, resolution and rate, then select **Apply display**. The **Preview** line and confirmation dialog show the new size, refresh rate and aspect ratio. Choose **Keep changes** within 15 seconds. If the picture disappears, wait for the previous mode to return. **Revert** restores it immediately. **Preferred mode** selects the screen’s recommendation for you to try. **Forget saved modes** returns to automatic selection at the next sign-in. If necessary, boot with **Safe graphics** to skip mode changes.

A wide VM window can show margins on either side of a 4:3 desktop. Use the [0.7.1 launcher](build.md#trying-a-build) for proportional resizing in an accelerated QEMU window.

![Loom previewing 1280 × 960 at 60 Hz in a wide QEMU window](loom-display-fit.png)

**Graphics** shows the OpenGL renderer. Turn off **Hardware acceleration** to request software rendering for Garrett, Web and Rain. **GPU compositing in Web** controls Web separately when acceleration is available. Reopen the affected apps after a change. **Window buffering** takes effect while the desktop is running. Leave it on **Automatic** unless you see redraw problems while dragging windows. Try the [Rain benchmark](graphics.md) at 120 or 200 FPS without changing the display rate.

**Sound** lets you choose the default output, adjust volume, mute and play a test sound. If an input device is available, you can also select it, set the input level or mute the microphone. Choose **Refresh devices** after plugging in a device. Open **Advanced mixer** for individual apps, ports and profiles. The [VM launcher](build.md#trying-a-build) supports playback only.

On installed systems, confirmed display and graphics choices stay in your account. An unavailable display mode falls back to automatic selection. WirePlumber manages audio settings. Live sessions discard changes at shutdown. [Troubleshoot display and sound](graphics-settings.md)

### Mail

Open **Mail** from Home or the taskbar, press **Ctrl+M** in Home, or run `mail` in Terminal. Choose a provider to open an inbox in Mail or use Proton Mail in MeshTor Web. Mail needs Tor web access on the selected Internet. You can open the setup window while Tor connects.

![Mail in Loom with Guerrilla Mail selected and the Create address button ready](loom-mail.png)

| Service | What you can do | What to enter |
| --- | --- | --- |
| [Guerrilla Mail](https://www.guerrillamail.com/GuerrillaMailAPI.html) | Receive mail for an hour. Anyone who knows the inbox name may be able to read it. | Choose **Create address**. No key is needed. |
| [Temp-Mail.io](https://docs.temp-mail.io/docs/getting-started) | Receive mail until the temporary inbox expires. The provider sets the lifetime and request limits. | Enter your API key and choose **Create address**. |
| [AgentMail](https://docs.agentmail.to/quickstart) | Create a two-way mailbox on the free plan or reopen one you own. New mailboxes occupy a slot on your account. | Enter your API key. Leave **Existing address** blank to create one, or enter an address and select **Open inbox**. |
| [Gmail](https://developers.google.com/workspace/gmail/api/auth/scopes) | Use an existing Google mailbox to read and send email. | Choose **Open Gmail** after entering a Google OAuth access token with `gmail.readonly` and `gmail.send` permissions. Never enter your password. Renew expired tokens through Google. |
| [Proton Mail](https://proton.me/support/tor-setup) | Read and send mail on Proton’s onion site. | Choose **Open Proton Mail** and sign in on Proton’s site in Web. Sign out there when you finish. |

**Copy** puts the active address on the clipboard. Use **Add inbox** for another account and switch addresses from the drop-down. Select a message to read it as plain text. Press **F5** to refresh now. The active inbox checks for new mail every 90 seconds. AgentMail sorts the latest 50 messages between folders. Gmail shows up to 12 recent messages per folder.

| Read a message | Write a reply |
| --- | --- |
| ![A sample garden meetup message open in the Loom inbox](loom-inbox.png) | ![A reply to the sample message with From, To, Subject and Send](loom-reply.png) |

*The two examples use fictional addresses and messages in the desktop app.*

For AgentMail or Gmail, choose **Compose** or **Reply**, check the recipient, enter a subject and choose **Send**. Mail accepts one recipient and up to 128 KiB of plain text. Check **Sent** before retrying an uncertain send. The reader skips remote images and attachments. Provider responses over 4 MiB cannot be displayed.

Closing Mail ends its local inbox sessions. Proton Mail stays open in Web. Keep your address and credentials somewhere safe if you plan to reconnect. Mailbox providers can read and retain mail. Keep sensitive messages and account recovery out of temporary inboxes. [Mail and identity](privacy.md#mail-and-identity)

### Browse onion sites

| Internets and the onion library | New tab |
| --- | --- |
| ![Web’s local library with BBC News, Ahmia, SecureDrop and 19 other destinations](loom-web.png) | ![A new Web tab with all six onion shortcuts in Loom](loom-new-tab.png) |

Find **BBC News** for reporting, **Ahmia** for onion search and **SecureDrop** for its newsroom directory on the first screen. You can also open them from a new tab. SecureDrop links here lead to its directory. Follow the newsroom’s own instructions and use Tor Browser for sensitive submissions.

Open **Web** from Home, type `web` in Terminal or follow an HTTP or HTTPS link. **Internets** is the local start page. The [small browser](../rootfs/usr/local/lib/meshtor/web.py) uses Debian’s WebKitGTK engine. It opens your selected local page without contacting a search provider. Use **Ctrl+L** to enter a full v3 onion address or an HTTPS hostname. Use the field **inside** the page for private `.mesh` names. **Alt+Home** closes the site and returns to Internets. **Ctrl+R** retries a page and **Esc** stops a slow connection.

### Play a video

On a site you trust, press **F10**, choose **JavaScript and media**, wait for the page to reload and press **Play**. Web supports embedded H.264 video with AAC audio in MP4, including fragmented MP4 through Media Source Extensions. It also supports WebM with VP8 and Opus.

If playback stays at zero, a site that serves video from another domain may need **Third-party HTTPS resources**. This also lets the page load third-party scripts. Playback still depends on the site and connection. Encrypted media requiring a DRM license is disabled. Some subtitles and video streams need additional GStreamer plugins and may not work on this image.

### Back, Forward and Home

**Back** and **Forward** use this tab’s history. At the first page Back is disabled. **Alt+Left** and **Alt+Right** use the same controls. **Alt+Home** closes the site, clears this tab’s history and returns to Internets.

In the [development build](web-surfing.md), Web can restore a page from memory while you stay on the same site. An unfinished draft or the previous contents of a page can reappear. Reload to check for changes. Save anything important before leaving a site. A site can opt out of restoration, and the browser can discard a page to save memory.

If your first page takes a while, choose **Skip images** while Web connects. That tab keeps loading over the same connection with the same script and form permissions. Press **Ctrl+I** to bring images back. You can also toggle images before visiting a site. Some sites need pictures for navigation or verification. Web still fetches page content and permitted resources.

Pressing Enter again on the same address during the initial request keeps that request running. Choose **Stop** or press **Esc** to cancel.

When you leave a site, Web closes its Tor route. It holds up to 32 eligible addresses in each direction in memory. Returning across sites opens a new route, so you may need to sign in again. Form submissions, Garrett account pages and addresses with common sign-in tokens are excluded from that list. **New private session**, a change of Internet or closing the tab clears the list.

### Copy and paste

Select text and use **Ctrl+C**, then focus the destination and use **Ctrl+V**. Web also has **Copy** and **Paste** buttons beside the address bar. Right-click in a text field for editing commands. Chat lets you copy messages from its read-only history. In Terminal use **Ctrl+Shift+C** and **Ctrl+Shift+V**. **Ctrl+C** in Terminal interrupts a command.

The VM has its own clipboard. For an optional one-time text transfer, install `python3-tk` alongside the [QEMU helper](../tools/live_pair.py) on the host and start it with `--single --clipboard`. Copy the text first, click **Copy to VM** or **Copy to host** in the separate **Clipboard** window, then paste in the destination. Each click transfers up to 16 KiB of plain UTF-8 text. No clipboard is synchronized in the background. Copied text can stay available to programs on either side after a transfer. Avoid sharing passwords or private keys.

<a id="privacy-in-meshtor-web"></a>

### Privacy in Web

In the hardened build, press **F10** to see the active site's permissions. Check the hostname before granting access. Changing access reloads the page and can clear a draft. The dedicated Garrett tool tabs keep scripts and third-party resources off.

**Web blocks file downloads even if you click a download link.** It also blocks website file pickers, print requests and script dialogs. A site that requires a file upload or a confirmation dialog may not work. The built-in Internets page runs separately and can still import a file you choose. This policy applies to Web. Other apps, terminal commands and the signed Garrett updater have their own controls.

| What you do | What Web does |
| --- | --- |
| Open a site | Creates a [disposable WebKit session](https://webkitgtk.org/reference/webkit2gtk/2.42.3/ctor.WebsiteDataManager.new_ephemeral.html) and a temporary local SOCKS5 listener with a separate [Arti isolation group](https://docs.rs/arti-client/0.44.0/arti_client/struct.TorClient.html#method.isolated_client). |
| Navigate within the same scheme and hostname | Reuses the session, in-memory data and eligible Tor connections. Cookies can identify you during this session. |
| Enable **Round page size for privacy** | Centers the page in a smaller area with standardized dimensions. Ordinary tabs use all available space by default, so websites can see the exact viewport size. Garrett tool tabs keep rounding enabled. |
| Enable **JavaScript and media** | Allows scripts from this site and media playback after a gesture. Third-party resources still need separate approval. |
| Enable **Third-party HTTPS resources** | Allows the site to fetch scripts, images and other resources from additional HTTPS servers. Some sign-ins and videos need this. |
| Turn off **JavaScript and media** or use **Text only** | Clears both permissions. Text only also removes images and forms. **Ctrl+I** toggles images separately in ordinary browsing. |
| Change scheme or hostname, follow a redirect to another site, or open a new tab | Starts with scripts and third-party access off, including on subdomains. Returning to the first site requires a fresh choice. |
| Select **New private session** | Reopens the address with both permissions off. The new route can share a guard or exit IP with the old route. URLs, accounts and behavior can still link sessions. |
| Return home, close the tab or change Internets | Releases the site session and its permissions. Clipboard contents can remain. |

The [browser](../rootfs/usr/local/lib/meshtor/web.py) uses UTC and English language preferences. It disables WebRTC, WebGL and Web Audio, rejects third-party cookies and refuses certificate exceptions. Its [content policy](../rootfs/usr/local/lib/meshtor/destinations.py) blocks downloadable fonts and restricts frames, with a narrow exception for verification widgets. The [gateway](../src/gateway.rs) limits plain HTTP in Web to the selected onion host. Losing the private route stops browsing.

**Web does not match Tor Browser’s fingerprinting protection.** WebKitGTK has a distinct fingerprint. Even with page size rounding, some screen and hardware attributes remain visible. With scripts allowed, canvas readback and other device signals can still identify you. Even without scripts, servers can observe request headers, TLS characteristics and behavior. The [Tor Project describes its own protections](https://support.torproject.org/tor-browser/features/fingerprinting-protections/) and [recommends Tor Browser for anonymity](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/). This release has no independent security audit.

On the **Internets** page in Web, press `/` or click **Find a site**. This filters the 23 bundled [destinations and sources](../rootfs/usr/local/lib/meshtor/browser/sites.json) on the device. Select a site to inspect the complete address, compare it with the publisher's current address, then choose **Open via Tor**. Sources include the [Tor Project](https://onion.torproject.org/), [Debian](https://onion.debian.org/), [The Guardian](https://www.theguardian.com/help/insideguardian/2022/may/30/guardian-launches-tor-onion-service), [Proton](https://proton.me/tor) and [Riseup](https://riseup.net/security/network-security/tor). A listing does not guarantee availability, safety or future ownership.

The first row includes **Hacker News**. Select it to check the address, then choose **Open via Tor**. It uses public HTTPS over Tor. The other 22 entries use onion addresses. [Web timing and connection behavior](web-surfing.md)

There are no site probes, remote fonts or remote icons on startup. The live peer count comes from the local transport. Web access needs a working Tor gateway and permission on the active Internet. It works with zero direct peers. Private Internets start with web access off. The LAN-only boot hides the library. Browser logins can identify you. [Tor onion services](https://community.torproject.org/onion-services/overview/) authenticate and encrypt the onion connection. A page can still lead you to ordinary sites. Verify the destination and use HTTPS on the public web.

### Publish and share

Choose **Discover** on the Internets page and scroll to **Global pages**. Use [**Publish a page**](global-pages.md) to share public text and an optional image, or [**Share site assets**](site-images.md#publish-a-pack) to package files for a site you control. You can open either editor while Tor connects. Publication requires Global and your confirmation.

![Global pages in Loom showing Publish a page and Share site assets](loom-global.png)

## Owner access and apps

**MeshTor OS 0.7.1** asks for a temporary password twice on the computer or VM console before opening the live desktop. Use 12 to 128 printable US keyboard characters, with no leading or trailing spaces. Nothing appears while you type. The desktop runs as `user`. Use your temporary password for full `sudo` access. Each invocation asks again. Run `sudo -i` for a root shell and `exit` to leave it. The root login starts locked. Rebooting discards the password.

**Older media with 0.6.7** has a different boot menu. The default live account has no administrator access. For that version, choose **Owner session** and use the temporary root password with `su -`.

Each installed account has its own home directory, desktop settings and saved Internets. Only the administrator can add accounts or install system packages through Software. Sign-out closes applications and the active account’s local portal. Screen lock keeps applications running. All users share the same unlocked disk, boot settings and installed packages. Administrators can access other users’ files. Power off to lock the disk.

On an installed system, root starts locked and the `user` account can use `sudo` with its login password. Run `sudo passwd root` only if you want to enable a separate root password. Changing a login or root password does not change the disk passphrase.

**To add Firefox ESR in MeshTor OS**, connect to Global or another Internet with web access. Run `apps` in Terminal and choose **5**. The installer refreshes Debian’s catalog and asks you to approve the package installation. Run `firefox-esr` from Terminal afterward. Web remains the default. Live installs disappear at power off. Use an encrypted installation to keep the browser and updates. Installing any browser alone does not grant it network access. It must support MeshTor's local proxy.

In a Tor session with web access enabled, run `apps` in Terminal, choose **Refresh catalog**, search by package name and choose **Install one package**. Or run these commands as the installed owner or live user on 0.7.1.

```bash
sudo apt update
apt search hello
sudo apt install hello
```

[APT configuration](../rootfs/etc/apt/apt.conf.d/95meshtor) sends Debian repository traffic through `socks5h://127.0.0.1:9150/`. The image uses HTTPS repositories with certificate checking and Debian archive signatures. APT resolves remote names through the proxy. [Debian proxy documentation](https://manpages.debian.org/trixie/apt/apt-transport-http.1.en.html) · [Debian archive authentication](https://manpages.debian.org/trixie/apt/apt-secure.8.en.html)

Installing packages executes code with administrative privileges. Use trusted packages only. A root process can change the firewall. An installed app that needs direct sockets, UDP or a custom port may fail. The package catalog, installed apps, downloads and temporary password disappear with the live session. Installed systems retain package changes. Check free memory before large installs.

**Tools** includes a file manager, text editor, system monitor and Python 3. For Python projects use `python3 -m venv myenv` and `source myenv/bin/activate`. Git, pip, nano, jq, curl, wget, ZIP tools and manual pages are included. Package installers other than APT may need their own proxy configuration.

**Games** opens The Sunless Reach, hosting and joining a multiplayer world, and 40 installed puzzles. Use **Next** for more puzzles. Multiplayer games and classic hosted rooms use their own ID and password. Keep those credentials separate from private network codes.

## Commands

Run `status --version` in Terminal to confirm the MeshTor OS version, even while offline.

Open **Terminal** and type the command directly. `meshtor` alone lists the available tools.

| Command | Purpose |
| --- | --- |
| `agent-garrett` · `accounts` | Open Agent Garrett or manage installed Linux accounts. |
| `status` · `wifi` | Check the gateway and direct peer count or open the network picker. |
| `web` · `web https://example.org` | Open the selected Internet’s start page or a specific web address in the default browser. |
| `mail` · `meshtor mail` | Create a temporary inbox or open a two-way mailbox through Tor. |
| `mesh-page` | Show your active owner ID or publish a device reading. See [Internets and devices](networks.md#internets-and-devices). |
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
