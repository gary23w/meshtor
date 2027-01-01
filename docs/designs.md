# Build your own MeshTor OS

**[Download the offline design kit](demos/meshtor-demos-0.7.0.zip?raw=1)** · [See the demos](demos.md#design-stacks)

Extract the ZIP and open **index.html → Design stacks** to try both examples. The included `design-kit` folder contains editable profiles and tools to rebuild the browser previews. The full repository includes the system build scripts and example hooks.

| [Harbour Post](../profiles/harbour) | [Late edition](../profiles/press) |
| --- | --- |
| ![Gazette layout with the ferry illustration](demos/harbour-post.png) | ![Monochrome reading list](demos/late-edition.png) |

Copy [Harbour Post](../profiles/harbour) to start with a complete example. It changes Web, Chat, Mail, Games & Tools, and the desktop. A hand-drawn pennant and ferry go on the front page. The profile also adds `harbour-log`, a terminal command that prints available memory.

## Build an image

Use a disposable x86-64 Linux build machine and the prerequisites in [the build guide](build.md). The profile runs with the same authority as the rest of the image build. Review its contents before running the last command.

```sh
cp -a profiles/harbour my-build
python3 -IB tools/build_stack.py my-build profiles/press --out my-build/designs.json
bash build.sh
sudo bash assemble.sh --profile "$PWD/my-build"
```

The first design is the default for new users. The second appears in **Settings → Design stack**. Choose **My settings** for the original desktop and personal prints. Using `assemble.sh` without a profile preserves the standard build.

For a quick check before assembling, run `python3 -B tools/wireframe.py --designs my-build/designs.json` and open `out/meshtor-designs.html`. This local preview includes the Web interface and a simulated visitor. It uses sample data and never joins a real network.

The following profile files are optional. A tools-only build can omit all designs.

| File | Purpose |
| --- | --- |
| `packages.txt` | Install extra Debian packages before configuration, one package name per line. Lines starting with `#` are comments. |
| `rootfs/` | Copy files over the image tree. Add launchers, themes, executables, defaults and services here. |
| `designs.json` | Load a compiled, revalidated catalog. Recompile after changing a source file. |
| `design.json` | Compile a single design if no catalog is present. No Lua runs during privileged assembly. |
| `prepare.sh` | Run inside the image as root before MeshTor configuration. Useful for file modes and package setup. |
| `finish.sh` | Run after configuration, before compression. Use for service changes and overrides. The package inventory is refreshed afterward. |

The hooks are trusted shell programs. The image tree has system mounts during the build. Treat hooks and overlays as code with access to the builder. Avoid putting credentials or member invitations into an ISO. For new system components, test the resulting image on each intended architecture. Aim to keep the base system idle until a user actually opens an app.

## Design a stack

Edit `design.json`. Version 1 requires `version` set to 1, a display `name`, and at least one of the following sections. Each design can be up to 8 KiB once compiled. Include up to 12 designs in a catalog.

- **looks** maps any of `web`, `chat`, `mail` and `tools` to print codes. In Web → Studio, choose a paper, illustration, type, spacing, size, layout and ink. Copy the code from Exchange. Ink is checked for readability.
- **desktop** sets the print, wallpaper treatment, panel position, clock, title alignment, pinned apps and Home order. Copy the field names from Harbour Post. Use named local shortcuts. A build profile can add completely new apps to the OS.
- **front** sets the page template, section order, navigation, feature, links, emblem and banner. The emblem is 8 by 8 pixels and the banner is 24 by 12. An asset reference looks like `{"asset":"pennant.art"}`. Draw one row per line in the same folder. Use `.` or `0` for empty space and `1`, `2`, `3` for local inks.
- **plugins** selects local features and supplies their content. The same file can include an illustrated challenge, a gallery of prints, and custom goals for a stamp book. The [Late edition](../profiles/press/design.json) example turns the stamp book off with `"stamps": {}`. Omitting the field uses the default [stamp book](../rootfs/usr/local/lib/meshtor/stamps.json).

A challenge has a title, prompt, 8 by 8 drawing, rule and choice. Rule 0 tests paper, 1 tests illustration and 2 tests type. Choices start at zero in Studio order. A gallery is a list of up to six `[title, artist, print]` entries. A stamp maps an app, `set` or `remix` to `[title, instruction, symbol, field, choice]`. Fields 0 through 5 follow the six Studio controls above. Use two nulls for an unconditional award. A remix always requires changing an imported print. Collecting requires a separate opt-in on this device.

For a new plug-in, implement the behavior in the trusted image, register a data validator in `stacks.PLUGINS` and connect a local view to that data. Older clients reject unfamiliar designs and keep their current settings. No rendering backend, hardware identifier, package list, file path, Lua, JavaScript or command is interpreted from a received stack.

### Optional Lua generation

Install Lua 5.4 on the build machine. Review the [pixel generator](../profiles/generator/proof.lua) and run the builder as a normal user.

```sh
python3 -IB tools/build_stack.py my-build profiles/press profiles/generator --lua --out my-build/designs.json
```

A generator returns a function of `x, y` starting at 1. It produces one ink number from 0 to 3 at each position. The builder supplies `width`, `height` and `math`, imposes a time limit and stores only the resulting pixels. Use trusted scripts. This convenience environment is not a security sandbox. You can also generate the entire source JSON with your own local tooling and pass the result to the compiler.

## Share a design

In Web, create an Internet and choose **Design to share**, or use **Share design** on an existing Internet. Sharing uses one signed page named `design.mesh`. The page carries the SHA-256 identifier of the exact compiled design. A visitor asks the same peer directly for a missing design after verifying the owner’s front page. The receiver validates the schema and identifier before saving it. The package is separate from the periodic front page and never enters Global discovery.

Visitors can use **Settings → Design stack** in Web or Start. Web updates immediately. Reopen native apps to pick up changes. Local prints for an individual Internet and that owner’s published cards take precedence on its own pages. Your private prints, custom desktop edits and earned stamps stay separate per design. High contrast takes priority over print colors. **Manage downloads** in Web removes an inactive download unless a local Internet is offering it. Removing a design keeps your local edits. The shelf holds 12 downloads and never silently evicts a design. For a full shelf, remove one and rejoin.

## Private boot

Select Private at boot. Skip the prompt, choose a saved visitor profile, enter a Tor Internet invitation, or enter an onion address. Web opens on the Internet you joined. **Make this Internet’s design my default** starts checked. It applies only the first verified offer for this join, within five minutes. A different Internet, a manual design selection or a replacement offer cancels pending adoption. Regular visits save designs for later selection. Choosing a design never installs a tool or executes a remote script.

An onion host can serve its Tor Internet invitation as one plain ASCII line at `/.well-known/meshtor`. The chooser uses a dedicated MeshTor route and requires a successful response without redirects. A bare address uses HTTP over the onion service. Enter an explicit HTTPS onion URL for TLS. The passphrase stays on the visitor’s device. Anyone who can read that file can obtain the invitation, so only publish it to the intended audience. If the host does not provide this file, paste its MeshTor invitation directly.

On a live system preferences last for this boot. A user on an encrypted installation can separately save access keys. The application never embeds an invitation in a design.
