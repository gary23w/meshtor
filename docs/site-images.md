# Public website assets on Global

Web can use a pack of images and simple styles on the first visit to a participating website. This requires the publisher's files, your choice to get them, and the live site's permission. The browser opens a fresh Tor connection to the site for the actual page. Ordinary address-bar visits and search results never query peers or use these packs.

## Get one copy

1. Choose **Global** and open **Web → Discover → Global pages**. Check the full origin. Anyone can claim a title or site. Compare the **Page ID** with the publisher through a trusted channel if possible.
2. Choose **Get assets**. Providers see that your mesh session requested this particular pack and when. A provider can change during the transfer. The files arrive over existing encrypted Global peer links and stay in memory.
3. Choose **Open … with assets**. Only the exact root address can accept them. A website can detect use of a pack, for example by seeing which files you skip. Avoid this mode for sensitive browsing. If the site declines, the browser uses the site's ordinary styles and fallback images.
4. **Share this copy on Global** is a separate decision. Sharing continues after closing a tab. Use **Stop sharing** or **Clear**. Copies already received by other people cannot be withdrawn.

## Subscribe for up to one hour

Choose **Subscribe** on a pack that offers updates. Select **1, 2 or 4 MiB** and confirm the background download. A subscription pins this origin and publisher key. This key links successive publications but does not establish who operates the site. Newer revisions must be signed by the same publisher for the same origin. A different key requires a new subscription.

- The limit charges 16 KiB per requested block, rounding the final block up and including retries. Encoding, Tor, discovery and protocol overhead add traffic beyond that limit. There is no automatic renewal. Up to three subscriptions can be active.
- Updates use existing direct offers, independently of whether you are browsing. They can continue while Web is closed. The browser never asks providers to fetch a missing file from a website. One background download runs at a time and foreground requests take priority.
- Choose **Open with assets** under **Subscriptions** to use the verified copy. A failed update leaves the previous verified copy available until it expires. Active subscriptions never volunteer your copy to other readers.
- **Unsubscribe** drops the saved copy and stops new requests. In-flight replies may arrive. Switching Internets, disabling Global web access or ending the session also clears subscriptions. A page that is already open can retain the assets it received.

## Publish a pack

In **Web → Discover → Global pages**, choose **Share site assets**. You can fill in the origin and pick files while Tor connects. Wait for Global before confirming publication.

![Share public site assets in Loom with a website origin, file picker and consent options](loom-assets.png)

Only distribute public material you own or have permission to share. Strip personal metadata. Use one to eight nonempty files totaling at most 1 MiB. Keep the ordinary fallback available to every browser.

1. Run `python3 -IB tools/site_images.py https://www.example.org hero.webp logo.png colors.css` from the checkout with project dependencies. The tool reads local files in order. It prints a header and sample CSS. Use the full v3 origin for an onion site.
2. Set the printed header on the **public root HTML document**. Use `Cache-Control: public, max-age=300` only if appropriate. Keep personalized pages, login screens and restricted assets out. Preserve your site's security policy.
3. Use the generated CSS variables for background images. For example, `background-image: var(--meshtor-webp-HASH, url("/hero.webp"))` refers to the file's lowercase SHA-256. Keep alternative text or accessible labels for meaningful images. The origin supplies the layout and fallback paths. Do not relax CSP for this feature.
4. Open **Share site assets** in Global. Enter the exact origin and choose the same files in the same order. Confirm permission and compare **Publisher header** with the deployed value. To issue signed revisions, check **Offer updates** on each publication. Clear the previous pack, publish for the same origin and check that option again. A different origin, a one-off publication, a network change or expiry of the one-hour publishing key ends the series. Relays keep the original signature.
5. Any change to origin, file order or bytes requires a new header. Withdrawing the header prevents new approvals even if someone still has an older copy.

### Build the pack alongside your website

Run these commands on your **public build output** after optimizing the files. Use a separate directory for MeshTor outputs. Keep the order and public filenames stable.

```sh
python3 -IB tools/site_images.py https://www.example.org public/logo.png public/hero.webp public/colors.css \
  --public-path /assets/ --output build/meshtor
python3 -IB tools/site_images.py https://www.example.org public/logo.png public/hero.webp public/colors.css \
  --public-path /assets/ --output build/meshtor --check
```

The first command writes or replaces three files locally. The second checks all three byte for byte and exits with an error for missing or stale output. Run the check against the artifacts you intend to deploy. Neither command contacts a website, starts a subscription or publishes to the mesh.

| File | How to use it |
|---|---|
| `meshtor.headers` | Configure this response header on the public root HTML only. Review caching and security policy separately. |
| `meshtor.css` | Adapt the sample tile selectors to your layout. Serve the image fallbacks under the specified directory. Keep ordinary styles and accessible labels usable without a pack. |
| `site.mtpack` | In **Share site assets**, enter the exact origin and choose this single local file. Check the title and consent options yourself. Compare **Publisher header** with the deployed header. |

The pack contains the origin, ordered public bytes and token. It has no signing key. Import verifies the origin, formats and token before publication. A matching token alone cannot establish ownership. The live server must still approve the pack at the time of use. Regenerate all three outputs when the inputs change.

### Publish the same files on HTTPS and onion mirrors

Use the repeatable `--mirror` option when you control more than one public site. Replace the example origins below. The onion origin must contain your complete v3 service address. The tool validates the origin list before reading the files. It builds every pack from the same local bytes.

```sh
python3 -IB tools/site_images.py https://example.org public/logo.png public/hero.webp \
  --public-path /assets/ --output build/meshtor \
  --mirror https://www.example.org --mirror "$ONION_ORIGIN"
```

The main files stay in `build/meshtor`. The first extra site gets `mirror-1/`, the second `mirror-2/`, up to eight. Repeating the command with `--check` verifies every requested output. Use a clean build directory when removing mirrors. The command leaves older unrequested directories alone.

For each site, choose the matching pack and place **its own** response header on the public root HTML. Verify that the image fallback paths work on every site. Do not publish a private mirror or use a public pack to associate sites whose relationship must stay secret. These are separate offers. No mirror lookup, automatic switching or cross-site authorization occurs.

The browser accepts either order of the two required cache directives, for example `max-age=300, public` or `public, max-age=300`. Extra, duplicated or malformed directives fail closed. The live page and all other authorization checks below still apply.

### Accepted files

- Static PNG, JPEG, WebP and a restricted single-image AVIF layout, with declared dimensions up to 2,048 by 2,048. The container checks are conservative. Unusual layouts may be rejected. WebKit handles pixel decoding in its sandbox. These checks do not guarantee a valid image or remove metadata.
- A simple ASCII stylesheet up to 8 KiB, with at most 64 rules. Each selector is one class starting with `.mt-` followed by a lowercase letter and up to 47 lowercase letters, digits or hyphens. An example is `.mt-banner { color: #117733; font-weight: 700; }`. The browser reconstructs the allowed declarations. Color, background-color and border-color take six-digit hex colors. Font-weight accepts 100 to 900 in steps of 100. Text-align accepts left, right, center, start or end. No arbitrary selectors, escapes, URLs, imports, scripts, positioning or font downloads are allowed.

## Authorization

PNG-only packs keep `MeshTor-Images: v1=…`. Mixed or non-PNG packs use `MeshTor-Assets: v2=…`. The checksum is the lowercase SHA-256 of ASCII lines ending in LF, including the last line. The first line is `meshtor-images-v1` or `meshtor-assets-v2`, then the canonical origin without the trailing slash, then each file's lowercase SHA-256 in order. The token is public. The live response supplies the authorization.

Only a fresh top-level GET to the exact HTTPS or onion root can opt in. The browser checks the HTML status, token, expiry, positive public max-age and absence of Set-Cookie, Vary, authentication challenges and partial content. Redirects, reloads, managed tabs, accounts, text mode and images-off mode cannot reuse an approval. Global peers receive no browser history, private cookies, form bodies, URL queries or WebKit cache entries through this feature. Public offers reveal the origin and requesting them can identify interests.

See [ordinary first visits and provider scaling](ordinary-first-live.md), [participating-site results](first-visit-live.md), [earlier PNG measurements](site-images-live.md), [Global controls](global-pages.md) and [the validation code](../rootfs/usr/local/lib/meshtor/asset_formats.py).
