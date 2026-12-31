"""Whole-disk installer. Only the dedicated live-ISO console may start it."""
import getpass
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

MEDIUM = Path("/run/live/medium")
IMAGE = MEDIUM / "live/filesystem.squashfs"
MAPPER = "/dev/mapper/meshroot"
BLOCK = Path("/sys/class/block")
GIB = 1024 ** 3
MIN_DISK = 12 * GIB
DISK = re.compile(r"/dev/(?:[sv]d[a-z]+|nvme[0-9]+n[0-9]+|mmcblk[0-9]+)")


class Cancelled(Exception):
    pass


class InstallError(Exception):
    pass


def run(*args, secret=None, capture=False):
    result = subprocess.run(args, input=secret,
                            stdin=subprocess.DEVNULL if secret is None else None,
                            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    if result.returncode:
        # Do not print input, argument lists or password helper diagnostics.
        name = args[2] if args[0] == "chroot" else args[0]
        details = "" if secret is not None else clean(result.stderr.decode(errors="replace")[-280:])
        raise InstallError(f"{name} failed ({result.returncode}). {details}")
    if capture:
        return result.stdout.decode().strip()


def clean(value):
    return "".join(c if " " <= c <= "~" else " " for c in value).strip()


def step(title):
    print(f"\n\033[1;36m{title}\033[0m", flush=True)


def devno(path):
    info = os.stat(path)
    if not stat.S_ISBLK(info.st_mode):
        raise InstallError("Cannot verify block device.")
    return f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}"


def eligible(disk, boot):
    if (disk["type"] != "disk" or not DISK.fullmatch(disk["path"]) or disk["ro"]
            or disk["size"] < MIN_DISK):
        return False
    for device in [disk, *disk.get("children", [])]:
        if (device["maj:min"] == boot or any(device["mountpoints"]) or device["ro"]
                or (device is not disk and (device["type"] != "part" or device.get("children")))):
            return False
    return True


def inventory():
    run("udevadm", "settle", "--timeout=20")
    if not IMAGE.is_file() or os.path.lexists(MAPPER):
        raise InstallError("Missing installation image or active meshroot volume.")
    if len(Path("/proc/swaps").read_text().splitlines()) > 1:
        raise InstallError("Swap must be inactive during installation.")
    source = run("findmnt", "-nro", "SOURCE", "--mountpoint", str(MEDIUM), capture=True)
    boot = devno(source)
    rows = json.loads(run("lsblk", "--json", "--tree", "--bytes", "--paths",
                          "-o", "PATH,TYPE,SIZE,RO,MODEL,SERIAL,TRAN,MAJ:MIN,MOUNTPOINTS",
                          capture=True))["blockdevices"]
    # Never guess which disk backs a loop mount, device mapper or multiboot ISO.
    if not any((d["type"] in ("disk", "rom") and d["maj:min"] == boot) or
               (d["type"] == "disk" and any(c["type"] == "part" and c["maj:min"] == boot
                                            for c in d.get("children", []))) for d in rows):
        raise InstallError("Use a directly written USB image or a virtual DVD.")
    result = {}
    for d in rows:
        if not eligible(d, boot):
            continue
        path = d["path"]
        node = BLOCK / Path(path).name
        if devno(path) != d["maj:min"] or any((node / "holders").iterdir()):
            continue
        # Kernel disk sequence changes if a device name is reused after hotplug.
        d["diskseq"] = (node / "diskseq").read_text().strip()
        d["source"] = boot
        result[path] = d
    return result


def describe(disk):
    fields = [disk["path"], f'{disk["size"] / GIB:.1f} GiB', disk["tran"],
              disk["model"], disk["serial"]]
    return "   ".join(clean(x) for x in fields if x)


def partition(disk, index):
    return disk + ("p" if disk[-1].isdigit() else "") + str(index)


def check_identity(before, current):
    disk = before["path"]
    if current.get(disk) != before:
        raise InstallError("Disk changed or became busy. Restart the installer.")


def make_partitions(selected):
    disk = selected["path"]
    check_identity(selected, inventory())
    run("sgdisk", "--clear", "--new=1:0:+2M", "--typecode=1:ef02",
        "--new=2:0:+512M", "--typecode=2:ef00", "--new=3:0:+1536M",
        "--typecode=3:8300", "--new=4:0:0", "--typecode=4:8309", disk)
    run("blockdev", "--rereadpt", disk)
    run("udevadm", "settle", "--timeout=20")
    now = inventory().get(disk)
    if not now or now["diskseq"] != selected["diskseq"] or now["maj:min"] != selected["maj:min"]:
        raise InstallError("Target disappeared while partitioning.")
    parts = [partition(disk, n) for n in (1, 2, 3, 4)]
    children = {d["path"]: d for d in now.get("children", [])}
    if set(parts) != set(children) or any(devno(p) != children[p]["maj:min"] for p in parts):
        raise InstallError("Could not confirm the new partition layout.")
    return parts[1:]


def password(label, minimum):
    while True:
        value = getpass.getpass(f"{label} ({minimum} to 128 characters)  ")
        if not value:
            raise Cancelled
        if not (minimum <= len(value) <= 128 and value.isascii() and value.isprintable()
                and value == value.strip()):
            print("Use printable US keyboard characters without initial or final spaces.")
            continue
        if value == getpass.getpass("Repeat to confirm  "):
            return bytearray(value, "ascii")
        print("Entries differ. Try again.")


def erase(buffer):
    buffer[:] = b"\x00" * len(buffer)


def uuid(device):
    value = run("blkid", "-p", "-s", "UUID", "-o", "value", device, capture=True)
    if not re.fullmatch(r"[a-fA-F0-9-]{9,36}", value):
        raise InstallError("Invalid volume identifier.")
    return value


def write(root, path, text, mode=0o644):
    dest = root / path
    dest.parent.mkdir(exist_ok=True, parents=True, mode=0o755)
    dest.write_text(text, encoding="utf-8")
    dest.chmod(mode)


def configure(root, disk, esp, boot, data, login, mode):
    def inside(*args, **kwargs):
        return run("chroot", str(root), *args, **kwargs)

    root_id = uuid(MAPPER)
    write(root, "etc/fstab",
          f"UUID={root_id} / ext4 defaults,noatime,errors=remount-ro 0 1\n"
          f"UUID={uuid(boot)} /boot ext4 defaults,nodev,nosuid 0 2\n"
          f"UUID={uuid(esp)} /boot/efi vfat umask=0077,nodev,nosuid,noexec 0 2\n"
          "tmpfs /tmp tmpfs mode=1777,nosuid,nodev 0 0\n")
    write(root, "etc/crypttab", f"meshroot UUID={uuid(data)} none luks,initramfs\n", 0o600)
    write(root, "etc/initramfs-tools/conf.d/resume", "RESUME=none\n")
    # Bring up the VM display before cryptroot asks for a passphrase. Firmware
    # framebuffer output may be unusable until the KMS driver has taken over.
    with (root / "etc/initramfs-tools/modules").open("a") as modules:
        modules.write("\nbochs\nvirtio_gpu\n")
    # Clear stale firmware text before the standard cryptsetup prompt.
    write(root, "etc/initramfs-tools/scripts/init-premount/meshtor-banner", r"""#!/bin/sh
if [ "$1" = prereqs ]; then exit 0; fi
printf '\033[2J\033[H\033[1;32mMeshTor OS - Encrypted disk\033[0m\n\n' >/dev/console
printf 'Enter your disk passphrase to start. US keyboard.\n\n' >/dev/console
""", 0o755)
    cmdline = "noresume nohibernate systemd.gpt_auto=0" + {"1": "", "2": " meshtor.private", "3": " meshtor.offline"}[mode]
    write(root, "etc/default/grub",
          'GRUB_DISTRIBUTOR="MeshTor OS"\nGRUB_TIMEOUT=3\nGRUB_DISABLE_RECOVERY=true\n'
          'GRUB_COLOR_NORMAL="light-gray/black"\nGRUB_COLOR_HIGHLIGHT="black/light-green"\n'
          'GRUB_DISABLE_OS_PROBER=true\nGRUB_CMDLINE_LINUX_DEFAULT="quiet"\n'
          f'GRUB_CMDLINE_LINUX="{cmdline}"\n')
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from accounts import install_profiles
    install_profiles(root, mode)
    write(root, "etc/meshtor-installed", "encrypted-root\n")
    write(root, "etc/sudoers.d/meshtor", "Defaults timestamp_timeout=0\n", 0o440)
    (root / "boot").chmod(0o700)
    units = root / "etc/systemd/system"
    for path in ("getty@tty1.service.d/live.conf", "getty.target.wants/meshtor-owner.service",
                 "graphical.target.wants/meshtor-test.service", "meshtor-owner.service",
                 "meshtor-test.service", "meshtor-install.service", "systemd-random-seed.service"):
        (units / path).unlink()
    for name in ("install.py", "owner", "test-boot", "live-login"):
        (root / "usr/local/lib/meshtor" / name).unlink()
    for name in ("sleep", "suspend", "hibernate", "hybrid-sleep", "suspend-then-hibernate"):
        (units / (name + ".target")).symlink_to("/dev/null")
    inside("usermod", "-aG", "sudo", "user")
    record = bytearray(b"user:") + login + b"\n"
    try:
        inside("chpasswd", secret=record)
    finally:
        erase(record)
        erase(login)
    inside("visudo", "-cq")
    step("5 of 5    Building the unlock prompt and boot files")
    inside("dpkg", "--purge", "live-boot", "live-boot-initramfs-tools")
    inside("update-initramfs", "-u", "-k", "all")
    initrd, = (root / "boot").glob("initrd.img-*-amd64")
    listing = inside("lsinitramfs", "/boot/" + initrd.name, capture=True).splitlines()
    if not {"cryptroot/crypttab", "scripts/local-top/cryptroot",
            "scripts/init-premount/meshtor-banner"}.issubset(listing):
        raise InstallError("Missing encrypted root support in the boot image.")
    inside("grub-install", "--target=i386-pc", "--recheck", disk)
    inside("grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi",
           "--removable", "--no-nvram", "--recheck")
    inside("update-grub")
    config = (root / "boot/grub/grub.cfg").read_text()
    if (not (root / "boot/efi/EFI/BOOT/BOOTX64.EFI").is_file() or
            f"root=UUID={root_id}" not in config or "boot=live" in config):
        raise InstallError("Boot file check failed.")


def install(selected, key, login, mode):
    step("3 of 5    Preparing the encrypted disk")
    esp, boot, data = make_partitions(selected)
    run("mkfs.vfat", "-F", "32", esp)
    run("mkfs.ext4", "-q", "-F", "-E", "nodiscard", boot)
    print("Creating LUKS2 keys. This can take a minute.", flush=True)
    run("cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2",
        "--pbkdf", "argon2id", "--pbkdf-memory", "524288", "--cipher", "aes-xts-plain64",
        "--key-size", "512", "--key-file", "-", data, secret=key)
    run("cryptsetup", "open", "--key-file", "-", data, "meshroot", secret=key)
    try:
        erase(key)
        run("mkfs.ext4", "-q", "-E", "nodiscard", MAPPER)
        # Do not recursively remove this path on failure. A mount could still be active.
        root = Path(tempfile.mkdtemp(prefix="meshtor-", dir="/mnt"))
        run("mount", MAPPER, str(root))
        try:
            step("4 of 5    Copying a fresh system from the ISO")
            os.umask(0o022)
            (root / "boot").mkdir()
            run("mount", boot, str(root / "boot"))
            run("unsquashfs", "-no-progress", "-processors", "2", "-f", "-d", str(root),
                str(IMAGE))
            (root / "boot/efi").mkdir(exist_ok=True)
            run("mount", "-o", "umask=0077", esp, str(root / "boot/efi"))
            for name in ("dev", "sys", "proc", "run/udev"):
                mount = root / name
                mount.mkdir(exist_ok=True, parents=True)
                run("mount", "--rbind" if name == "dev" else "--bind", "/" + name, str(mount))
                run("mount", "--make-rslave", str(mount))
            configure(root, selected["path"], esp, boot, data, login, mode)
        finally:
            os.sync()
            run("umount", "--recursive", str(root))
        root.rmdir()
    finally:
        run("cryptsetup", "close", "meshroot")


def wizard():
    print("\033[2J\033[H\033[1;32mMeshTor OS - Encrypted installation\033[0m")
    print("Offline setup - US keyboard - Press Enter at disk selection to cancel.")
    print("This erases ONE ENTIRE DISK. Back up your files first. No dual boot.")
    print("Files, software and settings use LUKS2. Boot files stay readable.")
    print("This does not securely wipe old data. Disconnect disks you want to keep.")
    step("1 of 5    Choose a disk")
    disks = inventory()
    if not disks:
        raise InstallError("No eligible disk. Attach an unused writable disk of at least 12 GiB.")
    for disk in disks.values():
        print("   " + describe(disk))
    selected = disks.get(input("\nType the full device path  ").strip())
    if not selected:
        raise Cancelled
    print("\n1   Join the global mesh automatically and allow private rooms")
    print("2   Private networks only. No global discovery.")
    print("3   Offline LAN. Encrypted local peer links. Peers see local addresses.")
    choice = input("Network mode [1/2/3]  ").strip()
    if choice not in ("1", "2", "3"):
        raise Cancelled
    step("2 of 5    Protect your system")
    print("Use a long, unique disk passphrase. There is no recovery password.")
    print("Nothing appears as you type. An empty first entry cancels setup.")
    key = password("Disk passphrase", 16)
    login = bytearray()
    try:
        print("\nChoose a different password for user login and administrator access.")
        login = password("Login password", 12)
        if key == login:
            raise InstallError("Disk and login passwords must be different.")
        print("\n\033[1;31mFINAL CHECK   All partitions and files will be lost.\033[0m")
        print(describe(selected))
        print("Mode   " + {"1": "Global and private", "2": "Private networks only", "3": "Offline LAN"}[choice])
        confirmation = "erase " + selected["path"]
        if input(f"Type '{confirmation}' to continue or press Enter to cancel  ") != confirmation:
            raise Cancelled
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        print("Keep the computer powered on until setup finishes.", flush=True)
        install(selected, key, login, choice)
    finally:
        erase(key)
        erase(login)
    step("Installation complete - The disk is locked")
    print("After power-off, remove the installation media and boot from this disk.")
    print("Unlock the disk, then sign in as user with the separate login password.")


def main():
    flags = set(Path("/proc/cmdline").read_text().split())
    required = {"boot=live", "meshtor.install", "systemd.unit=meshtor-install.service"}
    if (os.geteuid() != 0 or not required.issubset(flags) or not sys.stdin.isatty()
            or os.ttyname(0) != "/dev/tty1" or Path("/etc/meshtor-installed").exists()):
        sys.exit("Boot the dedicated installer from the MeshTor OS ISO.")
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    warnings.simplefilter("error", getpass.GetPassWarning)
    try:
        wizard()
    except (Cancelled, KeyboardInterrupt, EOFError):
        print("\nCancelled. No changes were made.")
    except (InstallError, OSError, ValueError, getpass.GetPassWarning) as exc:
        print("\nInstallation stopped.", clean(str(exc)))
        print("If partitioning started, the target may be incomplete.")
    finally:
        try:
            input("\nPress Enter to power off. ")
        except (KeyboardInterrupt, EOFError):
            pass
        subprocess.run(["systemctl", "--no-block", "poweroff"])


if __name__ == "__main__":
    main()
