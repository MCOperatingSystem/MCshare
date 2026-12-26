# SPDX-License-Identifier: GPL-3.0-or-later
"""What's different on Windows and Mac: folders, locked files, starting at login."""

import os
import shutil
import sys

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)
AGENT = "io.github.mcoperatingsystem.mc-share.buddies"

if WINDOWS:
    # below the person's AppData\\Roaming ("Local" is next to it)
    PLAIN_SAVES = (".minecraft", "saves")
    SAVES_PATTERNS = [
        ".minecraft/saves",
        "PrismLauncher/instances/*/.minecraft/saves",
        "PrismLauncher/instances/*/minecraft/saves",
        "ATLauncher/instances/*/saves",
        "MCOS Launcher/instances/*/saves",
        "../Local/MC OS/data/mcos-launcher/instances/*/saves",
        "../Local/MC OS/data/PrismLauncher/instances/*/.minecraft/saves",
        "../Local/MC OS/data/PrismLauncher/instances/*/minecraft/saves",
    ]
elif MAC:
    PLAIN_SAVES = ("minecraft", "saves")      # below ~/Library/Application Support
    SAVES_PATTERNS = [
        "minecraft/saves",
        "PrismLauncher/instances/*/.minecraft/saves",
        "PrismLauncher/instances/*/minecraft/saves",
        "ATLauncher/instances/*/saves",
        "MC OS/data/mcos-launcher/instances/*/saves",
        "MC OS/data/PrismLauncher/instances/*/.minecraft/saves",
        "MC OS/data/PrismLauncher/instances/*/minecraft/saves",
    ]
else:
    PLAIN_SAVES = (".minecraft", "saves")
    SAVES_PATTERNS = None                     # the ones in worlds.py


def worlds_home():
    """The folder the patterns start from."""
    if WINDOWS:
        return os.environ.get("APPDATA") or os.path.expanduser("~\\AppData\\Roaming")
    return os.path.expanduser("~/Library/Application Support" if MAC else "~")


def data_dir():
    if WINDOWS:
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local"), "MC OS", "data")
    elif MAC:
        base = os.path.expanduser("~/Library/Application Support/MC OS/data")
    else:
        base = os.path.expanduser("~/.local/share")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or base, "mc-share")


def user():
    return os.environ.get("USERNAME", "") if WINDOWS else os.getuid()


def locked(path):
    """Whether another program holds a lock on this file."""
    try:
        fd = os.open(path, os.O_RDWR)
    except PermissionError:
        return WINDOWS                        # (Windows doesn't even open it then)
    except OSError:
        return False
    try:
        if WINDOWS:
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def mc_share():
    """How to open MC Share's window, or None when it isn't there."""
    if not FROZEN:
        exe = shutil.which("mc-share")
        return [exe] if exe else None
    here = os.path.dirname(sys.executable)
    if WINDOWS:
        return [os.path.join(here, "..", "MC Share.exe")]
    return ["open", os.path.normpath(os.path.join(here, "..", "..", ".."))]


def start_at_login():
    """Mac: the backups also run when MC Share isn't open (on Windows the installer sees to that, on
    Linux the package)."""
    if not (MAC and FROZEN and sys.executable.startswith("/Applications/")):
        return
    import plistlib
    path = os.path.expanduser(f"~/Library/LaunchAgents/{AGENT}.plist")
    # (nothing happens at login once the app is gone)
    want = {"Label": AGENT, "ProgramArguments": [sys.executable, "--background"], "RunAtLoad": True,
            "ProcessType": "Background"}
    try:
        with open(path, "rb") as f:
            if plistlib.load(f) == want:
                return
    except (OSError, ValueError):
        pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            plistlib.dump(want, f)
    except OSError:
        pass
