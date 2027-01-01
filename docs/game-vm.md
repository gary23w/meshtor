# MeshTor game VM trial

The [0.7.3 launcher](https://github.com/gary23w/meshtor/releases/download/v0.7.3/meshtor-launcher-0.7.3.zip) includes an optional game profile. It starts a diskless guest, so a power-off discards game files. Steam itself and the games are separate downloads. For a library use an installed system with enough storage. Keep backups of your saves.

## Launch

Extract the entire folder. In PowerShell with Ubuntu, WSLg, KVM and a working QEMU GTK/VirGL installation, run

```powershell
.\tools\open_live.ps1 -Iso .\meshtor-os-0.7.3-amd64.iso -Gaming
```

On Linux under X11 with KVM, QEMU GTK, VirGL and glxinfo available, run

```sh
python3 tools/live_pair.py --gaming ./meshtor-os-0.7.3-amd64.iso
```

The game profile requests one 4 GiB guest and hardware OpenGL. It stops if the host cannot verify acceleration. When the host has enough available cores it places each vCPU on a separate core. It checks the QEMU video device before enabling the optional early-fence extension. On stock QEMU it keeps the standard graphics path. The launcher only requests audio playback. Clipboard transfers require a separate opt-in. Set up KVM, QEMU and the GL utilities first. [Host setup and launch requirements](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/build.md#trying-a-build).

### Choose a graphics adapter

Automatic selection remains the default. On a multi-GPU computer, add `-GpuVendor AMD`, `-GpuVendor Intel` or `-GpuVendor NVIDIA` to the PowerShell game command, or `--gpu-vendor amd`, `--gpu-vendor intel` or `--gpu-vendor nvidia` on Linux. The choice applies to that launch only. It distinguishes vendors, so two adapters from one vendor may still use the same device.

The launcher checks the OpenGL renderer and stops on a mismatch. WSL also needs a matching EGL draw and swap. It uses [Mesa's D3D12 adapter hint](https://docs.mesa3d.org/drivers/d3d12.html#envvar-MESA_D3D12_DEFAULT_ADAPTER_NAME). On native Linux it respects an existing [DRI_PRIME setting](https://docs.mesa3d.org/envvars.html#envvar-DRI_PRIME) or tries a matching PCI render node. Some drivers lack these controls. Remove the vendor option to restore automatic selection.

### Memory experiments

On Linux the optional `--base-pages` switch requests normal pages for the emulator process. On Windows use `-BasePages`. Both leave the system and guest kernel settings untouched. Larger and smaller pages have different costs under nested virtualization. This switch is experimental and off by default. In paired trials both page policies still missed the 120 FPS target. The stock setting yielded shorter worst foreground frames on both adapters. [Linux process-level memory controls](https://www.kernel.org/doc/html/latest/admin-guide/mm/transhuge.html#process-thp-controls). To reproduce the small memory test use `-MemoryMiB 1024` or `--memory-mib 1024`. Keep other VMs closed. Steam's initial downloads need more writable space than a small diskless session provides.

## Check both OpenGL stacks

The graphics checker in `tools/game_gl.c` renders four alternating triangles and reads a pixel back from each one. Test each architecture under your own desktop login in the guest after the Steam dependencies are installed. Build both checks as shown below and transfer the two Linux executables to a private executable folder there and use

```sh
chmod u+x gamegl32 gamegl64
./gamegl32
./gamegl64
```

For a VirGL VM expect `direct=1 path=virgl pixels=4/4` in both reports. Confirm host hardware acceleration separately. A direct GLX context by itself can still be a software renderer. Exit 2 means missing libraries or no usable X11/GLX context, 3 means bad pixels and 4 indicates software or indirect rendering. The check covers legacy OpenGL. It does not certify Vulkan, Proton, anti-cheat, controller support, network login or frame pacing in a specific title.

To build the checks from source on a multilib Linux toolchain

```sh
cc -std=c11 -O2 -s -m32 tools/game_gl.c -ldl -o gamegl32
cc -std=c11 -O2 -s -m64 tools/game_gl.c -ldl -o gamegl64
```

The binaries use the system X11 and OpenGL libraries at runtime. No driver files, game files or account data are included. [Valve's Linux client requirements](https://github.com/ValveSoftware/steam-for-linux) describe the 32-bit and 64-bit requirements.

Use a standard boot with web access for [Steam setup on 0.7.3](https://github.com/gary23w/meshtor/blob/v0.7.3/docs/loom.md#steam-for-linux). This launcher leaves the OS network restrictions unchanged. Valve may reject connections through Tor. Some games require UDP or other services the OS blocks. Signing in identifies your account.
