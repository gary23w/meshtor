# MeshTor OS in a browser

[All guides](README.md) · [Download MeshTor OS](../README.md)

<https://gary23w.github.io/meshtor/> starts the live desktop of the latest MeshTor OS release in a browser tab. The system runs in an x86-64 emulator compiled to WebAssembly. Nothing is installed.

An emulator is far slower than a real computer or a VM. Use the page to look around. For daily use, [download the ISO](installation.md).

## What you get

- **The release system.** The page boots the release's kernel and initrd and its root filesystem without `/usr/lib/firmware`, which an emulated computer does not use. The page shows which release it runs.
- **Offline mode.** The page starts the boot menu's offline entry. A browser tab cannot open the connections Tor needs, and the emulated network card is not connected to anything, so the system has no network.
- **A Storage folder.** `Storage` in the home folder is a 4 GiB disk kept in your browser. Files there are still there on your next visit. Everything else is gone when you close the tab.
- **Copy and paste.** **Copy to MeshTor** and **Copy from MeshTor** move plain text, up to 16 KiB at a time, between your clipboard and the system's. Nothing is shared until you press a button.

The system starts by asking for a temporary password of 12 characters or more. Type it, press Enter, then type it again. The desktop opens after that.

## What the page needs

A desktop browser with WebAssembly, IndexedDB and Web Crypto, and enough memory for the system's 2 GiB of RAM. The system image of release 0.7.4 is about 820 MiB. The page fetches it in 2 MiB parts as the system reads them, checks each part against its SHA-256 and keeps it in the browser for the next visit.

**Storage** above the screen shows how much the browser keeps and can erase the Storage folder or the downloaded image. Clearing the site's data in the browser removes both.

## How it differs from the ISO

- **Root filesystem.** [build_image.sh](../tools/web/build_image.sh) repacks the release root filesystem without `/usr/lib/firmware` and with zstd level 19, so the site fits GitHub Pages. It then compares the type, mode, owner and size of every remaining entry with the release and stops if any differ. The kernel and initrd are copied from the ISO unchanged.
- **Kernel command line.** [boot_flags.py](../tools/web/boot_flags.py) reads the offline entry from the release's own boot menu and changes three things: `persistence` replaces `nopersistence` so the Storage disk is mounted, `acpiphp.disable=1` is added because the emulated disk controller otherwise disappears during boot, and `bochs.defx` and `bochs.defy` are added for the display size the entry asks for.
- **Storage disk.** [make_storage.sh](../tools/web/make_storage.sh) makes an empty ext4 filesystem labelled `persistence`. live-boot mounts it at `/home/user/Storage`. The browser stores only the blocks the system has written.
- **Clipboard.** The buttons talk to the system's VM clipboard agent over a VirtIO console port named `meshtor.clipboard`, the same agent the [QEMU helper](desktop.md#copy-and-paste) uses.

## Emulator

The emulator is [v86_64](https://github.com/portlandhodl/v86_64), a 64-bit fork of v86 under the BSD 2-Clause license. [build_emulator.sh](../tools/web/build_emulator.sh) builds it from a pinned commit with [one patch](../tools/web/v86_64.patch), which gives the VirtIO console a named port for the clipboard and holds text for the system until it is ready to read it. The emulator starts with SeaBIOS and its VGA BIOS, which are under the GNU LGPL. The site carries the emulator's license, the LGPL text, the patch and a `SOURCE.txt` that names the commit.

## Build the site

On Ubuntu, with `clang`, a Rust toolchain with the `wasm32-unknown-unknown` target, Java, Node.js, `wget`, `genisoimage`, `squashfs-tools`, `e2fsprogs` and `fakeroot`:

```bash
bash tools/web/build_emulator.sh out/web/emulator
sudo bash tools/web/build_image.sh meshtor-os-0.7.4-amd64.iso out/web/image
bash tools/web/build_site.sh 0.7.4 out/web/emulator out/web/image out/web/site
```

Serve `out/web/site` with any static file server, over HTTPS or from `localhost`.

To check that the build starts, boot it without a browser. The test boots the menu's diagnostics entry and passes when the Storage disk is mounted and the desktop session is up:

```bash
node tools/web/boot_test.mjs out/web/emulator out/web/image out/web/site/storage \
    "$(python3 -I -B tools/web/boot_flags.py out/web/image/grub.cfg test)"
```

## How the site follows releases

The [Browser build workflow](../.github/workflows/web.yml) rebuilds the site from the latest release. It runs when a release is published, when the files of the browser build change, and on request. Each run:

1. Downloads the release ISO with [fetch_release.sh](../tools/web/fetch_release.sh) and checks it against the release's `SHA256SUMS`, and against the SHA-256 in the [installation guide](installation.md) when the guide describes the same release.
2. Runs the three build scripts.
3. Runs the boot test. A release that does not start in the emulator does not replace the published site.
4. Publishes the site with GitHub Pages.

A tab that is running while the site is rebuilt cannot go on, because the image it was reading has been replaced. The page says so and asks for a reload. Files already saved in Storage are kept.

To go back to an earlier release, run the workflow by hand and give it that release's tag.
