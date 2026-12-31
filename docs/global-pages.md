# Global pages

## Send a page to nearby peers

Open **Web → Discover → Global pages** with Global selected and web access enabled. Scroll past **Discover Internets**. Choose **Publish a page** for text and an optional image, or [**Share site assets**](site-images.md#publish-a-pack) for files authorized by a website. Both editors open while Tor connects. You can prepare a draft then, but you need a Global connection to publish it. Keep the editor open until you finish.

![Global pages with Publish a page and Share site assets together below the onion library](loom-global.png)

1. Choose **Publish a page**. Add a short title, up to 512 KiB of public plain text and, optionally, a static PNG up to 1 MiB and 2,048 pixels on each side. Check the text, image and metadata for personal details. Confirm that you have permission to publish.

   Select **Publish for one hour** when Global is ready. Scroll inside the dialog if needed.
2. Give the page ID to readers through a trusted channel if they need to recognize your copy. Anyone can choose the same title. A new publication gets a new signing key.
3. Keep Global running. Sharing stays on when you close a tab. **Stop sharing** keeps a local copy and stops answering new requests. **Clear** drops the local copy. A transfer already in flight may still arrive. Other members can keep copies. You cannot recall them.

![The Publish on Global editor with title, public text and optional image fields](loom-publish.png)

## Read or relay

1. Look for an offer under **Global pages**. Check its **Page ID** against the full ID from the publisher. An offer alone does not download its text or image.
2. Choose **Get page**. A serving peer learns that your mesh identity requested pieces of this page and can observe timing. The reader shows the verified start of the text while later pieces arrive. Use **Pause** or **Resume** if needed.
3. **Share this copy on Global** is optional. It becomes available after the entire copy passes verification. Your direct neighbors can then obtain that exact signed page from you. The page can reach additional people when a reader explicitly shares it with their own neighbors.
4. Use **Clear** before opening a different page. Switching Internets, disabling Global web access or ending the session discards the selection and sharing state. Offers disappear when they expire or providers disappear.

Older versions can still use Global chat and discovery. They cannot exchange these pages. No hub, persistent publisher account or shared web exit is required.

## How Global switches providers

You can leave the transfer running if a provider slows down. The reader compares [current link measurements](privacy.md#how-global-chooses-a-connection), recent verified block times and queued work. It can choose a different supplier for the next batch. Only peers offering the same signed publication qualify. Each supplier you use can see the request.

If a provider goes silent, the reader can reassign up to eight unfinished blocks once before the usual timeout. It keeps verified blocks and checks late replies against the original request and expected digest. The reader waits at least 1.5 seconds of silence for this early retry, or 0.75 seconds if the transport already reports a stall. A slower alternative can warrant a longer wait. Download limits still apply. With just one provider, there is no alternate copy to switch to.

The [live handoff test](../tests/live_quality.py) starts three temporary clients on a separate discovery group over Tor. One shares a signed page and a second fetches, verifies and re-shares it. The test pauses the reader's preferred provider just before the request. In one run, the initial link estimates were 555 ms and 662 ms. The reader reassigned the request after 1.66 seconds and verified all 21,560 bytes after 2.23 seconds, including the wait. The paused provider became eligible again after resuming. These times exclude discovery and setup of the second copy. They describe one transfer on those Tor circuits.

When [Global Web](privacy.md#how-global-handles-a-slow-website) is receiving a large HTTPS response or waiting on a slow connection, new peer requests make room for it. The reader lets outstanding work finish and limits refills to four pending blocks for your selected page or pack and two for a background subscription. Normal scheduling returns about five seconds after the last indication of load. Chat and the checks on every block stay active.

The [combined test](../tests/live_global_web.py) can run with zero peers or with a temporary supplier. It deliberately delays the first TLS handshake to the Tor Project's HTTPS check, completes it, and checks whether the next request in the same Web session uses a different exit. The test compares exit addresses in memory. With a supplier it also checks the reduced request window and verifies the entire signed page.

## What the implementation does

- **Distribution.** The [transport](../src/live.rs) advertises a capability on authenticated Global links. [The local protocol](../src/social.rs) sends one public message to a single compatible direct neighbor using the directory connection. It keeps chat, private rooms and directory listings separate. A publisher advertises a small signed index. It contains a title, an ephemeral public key, an expiry, text and page lengths and an ordered list of block digests. A holder can re-offer the signed index unchanged.
- **Scheduling.** [The reader](../rootfs/usr/local/lib/meshtor/bulletins.py) requests different 16 KiB blocks from up to three providers at a time. It sends a small request to new sources, favors quick responses and accounts for each provider's outstanding work. Small pages use one provider at a time. The existing [transfer loop](../rootfs/usr/local/lib/meshtor/editions.py) can recover a silent tail, reassign missing blocks and cap attempts. If a provider stalls, disconnects or runs through its allowance, another can take its place. Across a whole download, more than three providers may see your request.
- **Progressive display.** Ed25519 verifies the index. SHA-256 verifies the expected length-checked blocks. Only contiguous verified text goes to the [reader](../rootfs/usr/local/lib/meshtor/browser/bulletins.js), as text nodes. A split UTF-8 character waits for its remaining bytes. The PNG appears only after full verification and static-image checks. No links are followed. HTML, scripts, archives and installers have no execution path here.
- **Resource controls.** One selected publication stays in memory. The normal window holds eight outstanding blocks. On transfers of at least 16 blocks, two providers returning verified data allow up to twelve outstanding blocks. A sender serves up to 48 blocks per peer and 72 overall in a ten-second window. With less than 384 MiB available memory, only one usable CPU, high recent load or unavailable measurements, these limits fall to four outstanding blocks, two providers and 16 per peer or 24 total. Text blocks can be compressed independently when this saves space. Decompression is bounded. The Rust channel also limits message size, receive bursts and queue use. Transfer attempts pause after 150 seconds. Signed pages expire within an hour.
- **Website packs.** [Site assets](site-images.md) have separate controls for one-off retrieval and up to three session-only subscriptions. Only publishers who explicitly offer signed updates reuse an origin-specific key for up to an hour. One background transfer at a time uses the same limits and yields to foreground requests.
- **Privacy.** Ordinary HTTPS, onion browsing, searches and signed-in sessions remain on the browser's per-site Tor path. The Global protocol has no access to the browser's URL, requests, cookies, history or cache. It never looks up a hash of a visited URL. Page titles and IDs are public to compatible neighbors. A signature binds the publisher's bytes to a key and does not establish the real author or the safety of what they wrote. Global is untrusted. Listings can be misleading, providers can withhold data, and peers can associate a request with a session. Do not share secrets.

For subsequent transfers, the reader remembers how long verified blocks took to arrive from each direct neighbor. The estimate stays in memory, contains no site or pack identifiers and expires after 90 seconds without another verified sample or when the neighbor leaves. Foreground and subscription transfers share these estimates. The reader weighs time against outstanding work, gives slower providers a small probe and prefers responsive sources for the final blocks. A slower source can take over if a faster one leaves, stalls or exhausts its allowance. Ordinary browsing contributes no samples.

See [the live Tor measurements](global-scaling.md) for signed pages and [the staged first-visit tests](ordinary-first-live.md) for ordinary browsing and website packs.
