# MeshTor OS 0.6.0 Coast

Coast is a local, unsigned amd64 preview. It builds on the [Pulse preview](pulse-preview.md). Boot the ISO to try it without installing. An ISO does not upgrade an existing installation in place. The install option erases the selected disk.

## Choose how to sign in

| Boot choice | How it works |
| --- | --- |
| Start MeshTor OS live | Opens the desktop as `user` automatically. |
| MeshTor OS live - Sign in as user | Shows the local Linux login screen. Enter `user`, press Enter, enter `meshtor` and press Enter. The terminal hides the password. |
| Owner session | Set a temporary root password at the physical console. After the desktop opens, run `su -` and enter that root password. |
| Encrypted installation | Choose your own disk passphrase and a separate login password. Use the latter for administrator commands as the installed owner. |

The live password is public. It provides no protection from other people with access to the machine. It grants no administrative rights. Root stays locked on a normal live boot. Additional installed users have their own logins. An installed disk never needs the live password.

## Desktop

The taskbar shows a single row of open applications. Select the mint silhouette next to Web to open Agent Garrett. The matching Home shortcut, window icons and launcher use [the same silhouette](../rootfs/usr/local/share/meshtor/agent-garrett.png) from the Agent Garrett project. The launcher keeps its buttons visible while you scroll the permissions on short screens. Both palettes use plain window buttons that change color on hover.

Use **Super+Space** for Home. **Super+F1**, **Super+F2** and **Super+F3** still switch workspaces. The workspaces share your login and mesh connection.

## Web

- **Super+B** opens the address bar. **Ctrl+T** opens a new tab with three onion shortcuts. No site is contacted to draw them.
- **Ctrl+L** focuses the address bar. Press Enter on a hostname or full web address to open it. For a phrase, choose **Search DuckDuckGo** to submit it to the bundled onion search provider. Typing alone never sends search suggestions. A search you submit discloses your query to that provider.
- **Esc** or the toolbar Stop button cancels a load. **Ctrl+R** retries. A progress line and spinner leave the page unobstructed. When opening a publisher’s reading copy, the excerpt is labeled separately from the live site.
- Right-click a link for **Open link in new tab**. A new tab inherits the source tab’s restrictions and gets a separate site connection. **Ctrl+W** closes a tab. **Alt+Home** returns to your current Internet.
- **F10** opens page controls, including zoom, images, scripts, third-party HTTPS and text mode. **Ctrl+0** resets zoom. **F6** shows connection details.

Normal tabs start with scripts and third-party HTTPS enabled. This exposes more information to websites. Text mode and tabs controlled by Garrett keep scripts and external frames blocked. The browser continues to use per-site Tor connections, temporary WebKit storage, certificate checks and blocked direct network access. MeshTor Web does not provide Tor Browser’s full fingerprinting protections.

## Sign in to Garrett

Select **Open Garrett** and then **Sign in with Agent Garrett** inside the app. Use the email form in the dedicated window. Enter your one-time code there and review the requested access. **Create account** opens hosted email enrollment. An account created separately still needs to be connected from the app. Cloudflare authorization is a separate optional flow.

The browser and desktop control checkboxes start off. You can leave them off to sign in. The optional tools do not receive the account WebView. The harness has its own tools with your Linux user permissions. Hosted sign-in identifies your account to the service. Using Tor does not make an authenticated session anonymous.

Each provider gets a temporary view with a separate gateway policy. The Garrett view can reach `agent.garrettstimpson.ca` and the [Cloudflare verification origin](https://developers.cloudflare.com/turnstile/reference/content-security-policy/). The Cloudflare view can reach its dashboard, its API and the verification origin. Only the verification origin is allowed in external frames. Other identity providers require their own supported flow. Provider challenges and rejection of Tor exits remain possible.

The harness uses port 8787 on loopback. MeshTor checks the provider, exact callback address, one-time state and Garrett’s [authorization issuer](https://www.rfc-editor.org/rfc/rfc9207.html). A local helper delivers the validated response to the app, which handles PKCE and token storage. Ordinary websites get no loopback permission. Start again from the app if the request expires. Do not paste authorization addresses or codes into chat.

## Verification

The image was assembled from the SHA-256-checked Pulse filesystem, the rebuilt gateway and updated desktop files. The package manifest was unchanged. The finished image was extracted to check the boot menu, firewall, login configuration, panel, masks, icons and packaged files. The live login and automatic start both reached the desktop in disposable VMs. The encrypted install used a fresh 14 GiB virtual disk with the network adapter removed. After shutdown, the VM booted from that disk alone, requested its disk passphrase, rejected the public live password at Linux login, then opened the desktop with the password selected at installation.

The [account VM exercise](../tests/account_vm.py) started the packaged harness with a throwaway local profile, authenticated locally, started both provider flows and inspected the hosted forms without entering credentials. In separate runs over Tor, the Garrett form appeared after 5, 2 and 7 seconds. The Cloudflare form appeared after 7, 10 and 7 seconds and its verification frame returned HTTP 200. Timings begin when opening the account view, after the app starts OAuth.

Both return paths also passed an isolated test using real WebKit navigation, a synthetic authorization response and a local test listener. The Garrett service’s local desktop OAuth tests passed. These checks do not prove completion of a hosted email code, a human challenge, account consent or a live token exchange.

### Live Tor page loads

Two fresh guests connected to each other in a private test mesh over live Tor. They used the same gateway and browser policies as the image. A later visual adjustment reduced the progress indicator to a thin line and reserved space for the toolbar status. Each visited the same five targets in opposite orders. The Tor Project check confirmed Tor on both. Timings are seconds from submission. Readability is the benchmark’s rendered-text check. The byte column combines incoming and outgoing traffic across both guests during those visits, including background mesh activity.

| Target | Readable on VM 1 and VM 2 | Complete on VM 1 and VM 2 | Combined bytes |
| --- | --- | --- | ---: |
| Debian HTTPS | 4.16, 2.22 | 10.82, 5.09 | 5,122,680 |
| Tor Project onion | 3.73, 2.74 | 8.97, 7.38 | 2,755,276 |
| Tor check JSON | No text measurement | 8.06, 1.31 | 35,084 |
| Tor Project HTTPS | 0.77, 1.39 | 5.80, 7.34 | 2,924,518 |
| Debian onion | 12.58, 11.99 | Both exceeded 52 seconds | 5,129,528 |

Eight of ten requests finished within the 52-second limit. Both Debian onion visits showed readable text before that limit. In the earlier two-guest run, eight of ten also finished. One Debian HTTPS visit failed before rendering and one Debian onion visit exceeded the limit. These samples use different Tor circuits. They do not establish a speed gain from the UI changes or a prediction for other users.

An initial pair of browser protection tests stopped during Tor check requests. On a fresh pair both completed the sandbox, script, viewport, storage reset, restricted destination, redirect, retry and connection revocation checks.

One [Garrett tools run](../tests/garrett_vm.py) reached the browser but failed while reading Debian. A fresh guest passed the complete exercise, including local login, plugin registration, desktop control, Neovim, separate browser tabs, reading and following links over Tor, and revoking tool access.

### Local image

`meshtor-os-0.6.0-coast-amd64.iso` is 1,088,501,760 bytes. Its SHA-256 is `4c742dc7f4526d190ec4016fc86e668cca8c9eb6578e401497aa1078e6da328d`. The checksum detects changes to the file. Verify the source of any image before booting it.
