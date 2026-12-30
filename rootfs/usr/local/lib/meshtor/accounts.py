"""Linux console profiles. Passwords go directly to login and passwd."""
import grp
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

INSTALLED = Path("/etc/meshtor-installed")
UNITS = Path("etc/systemd/system")
NAME = re.compile("[a-z][a-z0-9_-]{1,30}")


def administrator():
    return os.getuid() == 0 or grp.getgrnam("sudo").gr_gid in os.getgroups()


def profile(root, name, uid):
    """Use the live portal's sandbox, but scope its lifetime to one login."""
    if not NAME.fullmatch(name) or not 1000 <= uid < 60000:
        raise ValueError("Invalid desktop account")
    units = root / UNITS
    manager = f"user@{uid}.service"
    service = f"mesh-pages-{uid}.service"
    source = (units / "mesh-pages.service").read_text()
    if not all(s in source for s in ("\nUser=user\n", "ReadWritePaths=/home/user\n", "[Install]")):
        raise ValueError("Unexpected portal unit")
    source = source.split("[Install]")[0]
    source = source.replace("[Unit]", f"""[Unit]
BindsTo={manager}
After={manager}
Wants=meshtor.service mesh-tools.service
ConditionPathExists=/etc/meshtor-installed""")
    source = source.replace("\nUser=user\n", f"\nUser={name}\n")
    source = source.replace("/home/user", "/home/" + name)
    source = source.replace("[Service]", f"""[Service]
ExecStartPre=+/usr/sbin/nft add element inet meshtor desktop {{ {uid} }}
ExecStopPost=+/usr/sbin/nft delete element inet meshtor desktop {{ {uid} }}""")
    dest = units / service
    with dest.open("x") as f:
        f.write(source)
    dest.chmod(0o644)
    wants = units / (manager + ".wants")
    wants.mkdir(mode=0o755, exist_ok=True)
    (wants / service).symlink_to("../" + service)


def install_profiles(root, network):
    # Do not enable the fixed live account's portal on installed machines.
    units = root / UNITS
    (units / "multi-user.target.wants/mesh-pages.service").unlink()
    # Only an active desktop should keep the peer identity and terminal
    # workers alive. The live image retains its original boot services.
    for service in ("meshtor.service", "mesh-tools.service"):
        (units / "multi-user.target.wants" / service).unlink()
        drop = units / (service + ".d")
        drop.mkdir(mode=0o755, exist_ok=True)
        (drop / "session.conf").write_text("[Unit]\nStopWhenUnneeded=yes\n")
    (root / "home/user").chmod(0o700)
    profile(root, "user", 1000)
    for file in ("nftables.conf", "nftables-offline.conf"):
        path = root / "etc" / file
        rules = path.read_text()
        line = '  oifname "lo" accept'
        if rules.count(line) != 1 or rules.count("table inet meshtor {") != 1:
            raise ValueError("Missing loopback rules")
        rules = rules.replace("table inet meshtor {", "table inet meshtor {\n set desktop { type uid; }")
        path.write_text(rules.replace(line, '''  oifname "lo" tcp dport 9173 meta skuid @desktop accept
  oifname "lo" tcp dport 9173 drop
''' + line))
    logind = root / "etc/systemd/logind.conf.d"
    logind.mkdir(mode=0o755, exist_ok=True)
    (logind / "meshtor.conf").write_text(
        "[Login]\nNAutoVTs=1\nReserveVT=0\nKillUserProcesses=yes\nUserStopDelaySec=0\n")
    mode = {"1": "Global", "2": "Private", "3": "Local cable"}[network]
    # agetty renders the banner, then hands the terminal to ordinary login.
    (root / "etc/issue").write_text(
        "\033[1;33m\n   [M]    MeshTor OS     /     LOCAL SIGN IN\033[0m\n"
        f"          Disk unlocked   |   {mode}\n\n"
        "   Enter your Linux username, then your login password.\n"
        "   First sign in as user. Passwords stay hidden as you type.\n\n"
        "   Settings > Accounts    Manage local logins\n"
        "   Power off              Lock the disk again\n\n")


def create():
    if os.geteuid() != 0 or not INSTALLED.is_file():
        raise PermissionError
    name = input("New username (2-31 lowercase letters, digits, - or _): ").strip()
    if not NAME.fullmatch(name) or Path("/home", name).exists():
        raise ValueError("Choose a new name beginning with a letter.")
    for lookup in (pwd.getpwnam, grp.getgrnam):
        try:
            lookup(name)
        except KeyError:
            continue
        raise ValueError("That name is already in use.")
    # The new account starts locked. Do not enable the login until the
    # private home, local portal and service dependencies have been created.
    subprocess.run(["/usr/sbin/useradd", "-m", "-U", "-K", "HOME_MODE=0700",
                    "-G", "meshdesk,audio,video", "-s", "/bin/bash", "--", name], check=True)
    account = pwd.getpwnam(name)
    if account.pw_dir != "/home/" + name or os.stat(account.pw_dir).st_mode & 0o077:
        raise ValueError("Could not create a private home.")
    profile(Path("/"), name, account.pw_uid)
    subprocess.run(["/usr/bin/systemctl", "daemon-reload"], check=True)
    print("Set a unique login password. Cancelling leaves the new account locked.", flush=True)
    subprocess.run(["/usr/bin/passwd", "--", name], check=True)
    print("Account ready. Sign out and use the new Linux login.")


def menu():
    if not INSTALLED.is_file():
        print("Use an encrypted installation to keep local accounts.")
        return
    print("MeshTor OS  /  Accounts\n\nSigned in as", pwd.getpwuid(os.getuid()).pw_name)
    print("Each account has a private home. Administrators can access all homes.")
    print("The disk passphrase and system software are shared.\n\n1  Change my login password")
    admin = administrator()
    if admin:
        print("2  Create a standard account")
    action = input("\nSelect a number or press Enter to close: ")
    if action == "1":
        subprocess.run(["/usr/bin/passwd"], check=True)
    elif admin and action == "2":
        subprocess.run(["/usr/bin/sudo", "--", "/usr/local/bin/accounts", "--create"], check=True)


def main():
    try:
        if sys.argv[1:] == ["--create"]:
            create()
        elif not sys.argv[1:]:
            menu()
        else:
            return 2
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError, KeyboardInterrupt, EOFError) as exc:
        print(str(exc) if isinstance(exc, ValueError) else "Account operation did not finish.")
        return 1
    return 0
