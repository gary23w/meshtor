"""Reattach the live text framebuffer after VirGL takes over from VGA or Xorg.

An old GTK display update can hide the newly bound guest texture. Repainting
the text alone only flushes that texture. Present the same storage under a
second framebuffer ID and restore the original, without disabling the output.
"""
import ctypes as c
import fcntl
import os
from pathlib import Path


# Linux DRM UAPI, drm_mode.h. Keep the mode and its exact timings opaque.
class Resources(c.Structure):
    _fields_ = [(k, c.c_uint64) for k in ("fbs", "crtcs", "connectors", "encoders")] + [
        ("num_fbs", c.c_uint32), ("num_crtcs", c.c_uint32),
        ("num_connectors", c.c_uint32), ("num_encoders", c.c_uint32),
        ("limits", c.c_uint32 * 4)]


class Crtc(c.Structure):
    _fields_ = [("connectors", c.c_uint64),
                *((k, c.c_uint32) for k in ("count", "id", "fb", "x", "y", "gamma", "valid")),
                ("mode", c.c_ubyte * 68)]


class Framebuffer(c.Structure):
    _fields_ = [(k, c.c_uint32) for k in ("id", "width", "height", "pitch", "bpp", "depth", "handle")]


def drm(fd, command, data):
    # DRM_IOWR on Linux x86-64.
    fcntl.ioctl(fd, 0xc0006400 | (c.sizeof(data) << 16) | command, data)


def rebind(fd):
    enabled = c.c_uint64()
    drm(fd, 0x43, (c.c_uint64 * 2)(1, c.addressof(enabled)))  # VIRTGPU_PARAM_3D_FEATURES
    if not enabled.value:
        return
    crtc_id, connector_id = c.c_uint32(), c.c_uint32()
    resources = Resources(crtcs=c.addressof(crtc_id), num_crtcs=1,
                          connectors=c.addressof(connector_id), num_connectors=1)
    drm(fd, 0xa0, resources)  # GETRESOURCES
    if resources.num_crtcs != 1 or resources.num_connectors != 1:
        return
    crtc = Crtc(id=crtc_id.value)
    drm(fd, 0xa1, crtc)  # GETCRTC
    if not crtc.valid or not crtc.fb or crtc.x or crtc.y:
        return
    fb = Framebuffer(id=crtc.fb)
    drm(fd, 0xad, fb)  # GETFB
    if not fb.handle or (fb.width, fb.height, fb.bpp, fb.depth) != (1280, 800, 32, 24):
        return
    original = crtc.fb
    fb.id = 0
    drm(fd, 0xae, fb)  # ADDFB aliases the same buffer. Closing fd frees the alias and handle.
    crtc.connectors, crtc.count = c.addressof(connector_id), 1
    crtc.fb = fb.id
    try:
        drm(fd, 0xa2, crtc)  # SETCRTC
    finally:
        crtc.fb = original
        drm(fd, 0xa2, crtc)


def refresh():
    # Only before a prompt on the active live tty1. Never take DRM master
    # from another client or touch a native graphics adapter.
    try:
        flags = Path("/proc/cmdline").read_text().split()
        if (os.geteuid() or "boot=live" not in flags or "video=Virtual-1:1280x800M@120" not in flags
                or "nomodeset" in flags or Path("/etc/meshtor-installed").exists()
                or Path("/sys/class/tty/tty0/active").read_text().strip() != "tty1"):
            return
        # The DRM card's PCI parent reports virtio_pci. Check the driver
        # actually providing the console framebuffer instead.
        if Path("/sys/class/graphics/fb0/name").read_text().strip() != "virtio_gpudrmfb":
            return
        cards = [p for p in Path("/sys/class/drm").glob("card[0-9]*") if p.name[4:].isdigit()]
        if len(cards) != 1:
            return
        with (Path("/dev/dri") / cards[0].name).open("r+b", buffering=0) as device:
            rebind(device.fileno())
    except OSError:
        # A busy display or unsupported ioctl must never prevent login.
        pass


if __name__ == "__main__":
    refresh()
