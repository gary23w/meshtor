# Build and release MeshTor OS

[All guides](README.md) · [Download MeshTor OS](../README.md)

Run the commands below from the repository root unless indicated otherwise.

## Build the ISO

For a custom build, see [design stacks and local build profiles](designs.md). You can supply tools, files, setup scripts, artwork and optional Lua-generated designs with `sudo bash assemble.sh --profile "$PWD/my-build"`.

Use a clean, trusted x86-64 Linux build VM. The project includes the MeshTor engine source and Cargo lockfile in [vendor/meshtor](../vendor/meshtor). No separate website checkout is needed. The desktop uses Openbox, tint2 and a small [Python launcher](../rootfs/usr/local/bin/mesh-home). The image includes Debian packages and selected non-free Wi-Fi firmware.

Use a recent stable Rust toolchain with Cargo (tested with 1.97.1), a C/C++ build toolchain and these Debian build packages. The build needs network access for Cargo dependencies, Debian packages and the latest stable Agent Garrett Linux package. [The installer](../install-garrett.sh) checks the signed package list with the same release key used by the desktop updater. It verifies the x86-64 Linux archive and runs the bundled launcher as an unprivileged user inside the image. An absolute `GARRETT_ARCHIVE` path can supply the archive locally. The file must match the current signed checksum, and release discovery still requires network access. The runtime firewall applies inside the booted image.

```bash
sudo apt-get update
sudo apt-get install build-essential pkg-config libssl-dev ca-certificates curl \
  debootstrap debian-archive-keyring squashfs-tools util-linux python3 gpg gpgv genisoimage
bash build.sh
sudo bash assemble.sh
(cd out && sha256sum --check SHA256SUMS)
```

[build.sh](../build.sh) stages the Rust sources, runs the release tests with Tor enabled and places three programs in `out/bin/`. [assemble.sh](../assemble.sh) uses root for debootstrap, chroots, temporary mounts and image assembly. Review it and [configure.sh](../configure.sh) first. Run `configure.sh` only through the assembler inside the image. Move any previous image, checksums and package list out of `out/` before rebuilding.

- `out/meshtor-os-0.7.4-amd64.iso` includes the live desktop and offline installer.
- `out/SHA256SUMS` contains its checksum and `out/packages.txt` records the installed package versions.
- Debian mirrors change over time. Rebuilds may produce a different hash. The published image is unsigned.

### Checking Garrett before release

MeshTor OS 0.7.4 keeps the signed Agent Garrett 1.1.80 package intact under `/opt/agent-garrett`. The desktop launcher opens a separate build under `/opt/meshtor-desk` for live colors, icons and taskbar sizing. A user-installed Garrett update takes precedence. The upstream signature covers the upstream package only.

GitHub may publish portable ZIPs before the Linux packages. When the latest release has a Linux ZIP and no package assets, the verifier asks APT for the stable amd64 version using an isolated cache and [MeshTor’s trusted Garrett key](../rootfs/usr/local/lib/meshtor/agent-garrett.sources). The Debian package hash from APT must match the signed manifest for that version on GitHub. The verifier then checks the Linux archive and installed files as usual. A partial upload, missing signature or failed repository check stops the build.

For the 1.1.80 bundle, [the installer](../tools/garrett_release.py) uses `out/bin/meshtor-desk` if present. Otherwise it downloads the [compressed desk](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-desk-0.7.4-amd64.gz). Both paths check the uncompressed executable against the [pinned SHA-256](../tools/meshtor-desk.sha256). The final ISO check repeats that comparison and verifies that the launcher, runtime and license match the signed package.

**To build the desk from source**, use a regular Linux x86-64 account with Zig 0.16.0, Git, patch and the X11 and OpenGL development headers. Run these commands before assembling the image.

```bash
git clone --branch v1.1.80 --single-branch https://github.com/gary23w/agent-garrett.git ../agent-garrett
bash tools/build_desk.sh ../agent-garrett
printf '%s  %s\n' "$(cat tools/meshtor-desk.sha256)" out/bin/meshtor-desk | sha256sum -c -
```

The [build script](../tools/build_desk.sh) exports [the tagged source](https://github.com/gary23w/agent-garrett/tree/e52e3583a715dfc4220a8d12e93df43a4a14b671) from the local clone, applies the [desk patch](../tools/meshtor-desk.patch) in a temporary directory and checks the version. See the [MIT license](../tools/meshtor-desk.LICENSE). Set `ZIG` to the compiler path, `GARRETT_PREFIX` to a prepared library prefix or `GARRETT_ZIG_PACKAGES` to an offline Zig package directory if needed. A different toolchain or build environment can change the bytes. Move a differing local executable out of `out/bin` to use the pinned download.

The assembler reads the finished ISO and compares the bundled files with a fresh copy of the latest verified Linux package. An unavailable release, an invalid signature, a stale cache or a version change stops the build. Allow about 1.5 GB of temporary space for this check. For a preview or repack, start with a disposable image tree named `root`, omit the old `opt/agent-garrett`, `opt/meshtor-desk`, `usr/share/applications/agent-garrett.desktop` and `usr/local/bin/garrett` entries during extraction, then run `bash "$src/install-garrett.sh" root` before compression. Here `$src` is the absolute path of this checkout.

Use `python3 -I -B tools/garrett_release.py verify path/to/image.iso` to check a candidate without publishing. This compares against the current stable Linux package, so old images are expected to fail when that package advances. The version and signed archive digest used at build time are recorded in `/opt/agent-garrett/release.sha256`.

For a public release, stage the ISO, SHA256SUMS, compressed desk, launcher, source files, SOURCE-SHA256SUMS and notes in a GitHub release draft with its matching tag and commit. Check the publishing account and boot the candidate. Use `python3 -I -B tools/publish_iso.py DRAFT_ID path/to/image.iso` with the authenticated GitHub CLI. This command publishes the draft as latest only after matching the uploaded ISO and checksum to the local image and running the Garrett check again. If Garrett has advanced, rebuild and retest before publication.

For a release, run the publisher from a Git checkout with the release tag available locally. The [runtime check](../tools/verify_runtime.py) reads the SquashFS from the candidate ISO, compares each tracked file under `rootfs` to the tagged tree and checks the version and installed components. It also checks all three generated taskbars for the tagged launcher order and a single logout handler. You can run it before publishing with `python3 -IB tools/verify_runtime.py out/meshtor-os-0.7.4-amd64.iso --commit v0.7.4`. Allow room for the temporary filesystem image.

When repacking an earlier image after a taskbar change, copy the updated runtime files first. Run `python3 -IB "$src/rootfs/usr/local/lib/meshtor/layout.py" "$PWD/root"` against the disposable image tree to regenerate the installed profiles before compression. A fresh build runs this step automatically.

### Trying a build

For a release ISO, you can download just the [0.7.4 launcher sources](https://github.com/gary23w/meshtor/releases/download/v0.7.4/meshtor-launcher-0.7.4.zip). Extract them and follow the included README. For hardware acceleration checks and GPU selection, see the [game VM guide](game-vm.md). The examples below use an ISO in a checkout’s `out` directory.

To try a build with QEMU and KVM, install `qemu-system-x86` on the build host and run the following as a normal user. This example creates a networked VM without a hard disk. It will contact Tor and participate in public discovery.

```bash
qemu-system-x86_64 -enable-kvm -cpu host -m 2048 -smp 3 -vga virtio \
  -nic user,model=virtio-net-pci -boot d \
  -cdrom out/meshtor-os-0.7.4-amd64.iso
```

For a single desktop, use `python3 tools/live_pair.py --single --auto-graphics out/meshtor-os-0.7.4-amd64.iso`. When the ISO lives on a Windows drive under `/mnt`, the helper makes a temporary Linux copy and verifies the copy against the original. Allow space for one ISO in `/tmp`. The copy is removed at normal exit. This check cannot authenticate the original.

On Windows with WSLg and KVM, run `./tools/open_live.ps1 -Iso .\out\meshtor-os-0.7.4-amd64.iso` in PowerShell from this checkout. The default Ubuntu distribution needs `qemu-system-x86`, `qemu-system-gui`, `x11-utils`, `x11-xserver-utils`, `mesa-utils` and Python 3. Use `-TwoD` for compatibility, `-Offline` to omit the network card or `-NoAudio` to omit sound. Add `-Clipboard` and install `python3-tk` in WSL for manual text transfer. The ISO stays read-only.

If the WSLg window stalls, try one VM at a time. Check whether menus and typed text update promptly in the host window. Rain measures drawing inside the guest, so it can report a high rate while the host falls behind. Save your work and shut down the live session before comparing the same ISO with `-TwoD`.

**Settings → Graphics** reports the session's rendering mode. To test a host with working QEMU GTK GL and VirGL support, add `--virgl` to the helper command. This enables 3D at both ends. The default 2D path measured lower input latency on our WSLg test system. Use `MESHTOR_SOFTWARE_RENDERING=1 web` in the guest to diagnose browser rendering problems.

The current helper checks QEMU's PulseAudio driver and local sound socket, including WSLg. When both work, the guest gets a playback-only HD Audio card. The host microphone stays disconnected. If the probe fails, the VM starts without the card. Use `--no-audio` to skip audio entirely. See [Display, graphics and sound](desktop.md#display-graphics-and-sound) for the controls.

Choose **Settings → Rain benchmark** or run `rain` to check animation smoothness locally. The test targets 120 FPS and reports frame times and stalls after about 11 seconds. Use **Run for 60 s** or `rain --minute` to test while typing in a second window. See [Testing graphics and input](graphics.md) for display selection, the 1 GiB VM configuration and the limits of a guest result.

For proportional resizing in a single accelerated window, install `gcc pkg-config libglib2.0-dev` alongside QEMU and GTK 3 on the Linux host or in WSL. The [launcher](../tools/live_pair.py) builds a small [GTK module](../tools/qemu/fit.c) in a private temporary directory and loads it in QEMU for that session. It centers the desktop and its input area together. If the module cannot be built, the launcher warns you and uses QEMU’s native sizing. Keep the window at its initial size in that case. The ISO alone cannot change the host viewer. See [Testing desktop and Web response](desktop-response.md) for the app launch, typing and scrolling checks.

For two side-by-side live VMs on Linux or WSLg, install QEMU with GTK support, `x11-utils` and `x11-xserver-utils` on the host. From an X11 session with access to KVM, run `python3 tools/live_pair.py out/meshtor-os-0.7.4-amd64.iso`. Each guest gets 2 GiB of RAM by default, three virtual CPUs, a VirtIO display, its own network and no disk. Use `--memory-mib` to set RAM per guest, or `-MemoryMiB` with `-Iso` in PowerShell. The helper sizes both GTK surfaces via X11. On WSLg, keep layout changes on that side to avoid a stale Windows mirror. If needed, run `python3 tools/live_pair.py --arrange PID1 PID2` with the two printed Linux process IDs to restore their layout without rebooting.

Use `-nic none` in place of the networking option for an offline trial. To try the installer, add a **new, empty** virtual disk to this example. Run `qemu-img create -f qcow2 meshtor-test.qcow2 24G` in a fresh directory and add `-drive file=meshtor-test.qcow2,format=qcow2,if=virtio` to QEMU. Select the installer from the ISO. After setup powers off, remove the `-cdrom` argument and change `-boot d` to `-boot c`. Keep the same virtual disk. Physical storage and Wi-Fi hardware remain untested.

## License

The project source uses the [MIT license](../LICENSE). Debian packages, firmware and third-party libraries retain their own licenses. Installed package copyright files are under `/usr/share/doc/` in the live system.

The [release](https://github.com/gary23w/meshtor/releases/tag/v0.7.4) includes the OS and MeshTor code in GitHub's source archives. [sources.tsv](https://github.com/gary23w/meshtor/releases/download/v0.7.4/sources.tsv) maps installed packages to sources and lists each source file's SHA-256. [SOURCE-SHA256SUMS](https://github.com/gary23w/meshtor/releases/download/v0.7.4/SOURCE-SHA256SUMS) covers the source archives, the source map and the installed package manifest.

The Debian source archives are [Luanti and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.7.4/debian-arcade.tar), [media decoders and dependencies](https://github.com/gary23w/meshtor/releases/download/v0.6.9/debian-media.tar), [graphics additions](https://github.com/gary23w/meshtor/releases/download/v0.6.3/debian-graphics.tar), [desktop additions](https://github.com/gary23w/meshtor/releases/download/v0.6.2/debian-desktop.tar), [browser and runtime](https://github.com/gary23w/meshtor/releases/download/v0.5.0/debian-browser.tar), [Debian A](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-a.tar), [Debian B](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-b.tar) and [fonts](https://github.com/gary23w/meshtor/releases/download/v0.4.0/debian-fonts.tar). MeshTor OS 0.7.4 includes the [Agent Garrett 1.1.80 Linux x86-64 archive](https://github.com/gary23w/agent-garrett/releases/tag/v1.1.80). The [build tool](../tools/garrett_release.py) resolves the stable version for each new image.

Extract the archive containing the package and use `dpkg-source -x` with its .dsc file. The [Rust crates](https://github.com/gary23w/meshtor/releases/download/v0.5.0/rust-crates.tar) contain the Rust dependencies for the Linux target. Verify individual crates against [Cargo.lock](../vendor/meshtor/Cargo.lock).
