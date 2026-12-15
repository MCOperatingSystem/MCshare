# SPDX-License-Identifier: GPL-3.0-or-later
"""Minecraft worlds, and only Minecraft worlds.

Backup buddies can't back up just any file, on purpose: MC Share finds the worlds in the
known launchers' folders by itself, and from each world it packs only the files that a
Minecraft world is made of (level.dat, region files, player data, stats, advancements,
datapacks, ...). A text file dropped into a world folder is left out. There is no
setting to add other files or folders.

Each world is packed into one encrypted file. Only the owner's backup key opens it.
"""

import fcntl
import hashlib
import io
import json
import os
import posixpath
import struct
import tarfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

HOME = os.path.expanduser("~")

# Folders whose "saves" folders hold worlds, per launcher. "*" is one instance folder.
SAVES_PATTERNS = [
    ".minecraft/saves",
    ".local/share/PrismLauncher/instances/*/.minecraft/saves",
    ".local/share/PrismLauncher/instances/*/minecraft/saves",
    ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/instances/*/.minecraft/saves",
    ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/instances/*/minecraft/saves",
    ".local/share/multimc/instances/*/.minecraft/saves",
    ".local/share/atlauncher/instances/*/saves",
    ".atlauncher/instances/*/saves",
    ".local/share/mcos-launcher/instances/*/saves",
    ".mcos-launcher/instances/*/saves",
    ".local/share/ATLauncher/instances/*/saves",
    ".var/app/com.atlauncher.ATLauncher/data/instances/*/saves",
    ".local/share/MCOS Launcher/instances/*/saves",
]

REGION_EXT = (".mca", ".mcr", ".mcc")
DATA_EXT = (".dat", ".dat_old", ".dat_mcr")
# extra kinds of files allowed only inside these folders of a world
TEXT_DIRS = {"stats", "advancements", "datapacks", "generated", "data"}
TEXT_EXT = (".json", ".mcfunction", ".nbt", ".mcmeta", ".snbt")
TOP_FILES = {"level.dat", "level.dat_old", "icon.png", "uid.dat"}
MAX_TEXT_FILE = 16 * 1024 * 1024
MAX_PACK_ZIP = 256 * 1024 * 1024


def is_world_file(rel: str, size: int = 0) -> bool:
    """True if a file (path relative to the world folder, with /) belongs to a world."""
    rel = posixpath.normpath(rel)
    if rel.startswith(("/", "../")) or rel == ".." or "\\" in rel:
        return False
    parts = rel.split("/")
    name = parts[-1]
    low = name.lower()
    if len(parts) == 1:
        return name in TOP_FILES
    if low.endswith(REGION_EXT) or low.endswith(DATA_EXT):
        return True
    top = parts[0]
    if top == "datapacks":
        if len(parts) == 2 and low.endswith(".zip"):
            return size <= MAX_PACK_ZIP
        if low == "pack.png" and len(parts) == 3:
            return True
    if top in TEXT_DIRS and low.endswith(TEXT_EXT):
        return size <= MAX_TEXT_FILE
    return False


class World:
    def __init__(self, path: str, label: str):
        self.path = path      # real path of the world folder
        self.label = label    # "Instance · World"

    def files(self):
        """(relative path, absolute path, stat) of every world file, sorted."""
        out = []
        for root, dirs, names in os.walk(self.path, followlinks=False):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
            for n in names:
                full = os.path.join(root, n)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if not os.path.isfile(full) or os.path.islink(full):
                    continue
                rel = os.path.relpath(full, self.path).replace(os.sep, "/")
                if is_world_file(rel, st.st_size):
                    out.append((rel, full, st))
        out.sort()
        return out

    def fingerprint(self, files=None):
        files = self.files() if files is None else files
        h = hashlib.sha256()
        for rel, _full, st in files:
            h.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
        return h.hexdigest()

    def newest_change(self, files=None):
        files = self.files() if files is None else files
        return max((st.st_mtime for _r, _f, st in files), default=0)

    def in_use(self) -> bool:
        """Minecraft locks session.lock while the world is open."""
        lock = os.path.join(self.path, "session.lock")
        try:
            fd = os.open(lock, os.O_RDWR)
        except OSError:
            return False
        try:
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(fd, fcntl.LOCK_UN)
            return False
        except OSError:
            return True
        finally:
            os.close(fd)


def _instance_label(saves_dir: str) -> str:
    parts = saves_dir.split(os.sep)
    if "instances" in parts:
        i = len(parts) - 1 - parts[::-1].index("instances")
        if i + 1 < len(parts):
            return parts[i + 1]
    return "Minecraft"


def find_worlds(home: str = HOME, skip=()):
    """Every world of every known launcher, once each (Prism's mirrors link to the
    MCOS launcher's folders, so the same world can show up twice)."""
    import glob
    seen = set()
    worlds = []
    skip = [os.path.realpath(s) for s in skip]
    for pattern in SAVES_PATTERNS:
        for saves in sorted(glob.glob(os.path.join(glob.escape(home), pattern))):
            try:
                entries = sorted(os.listdir(saves))
            except OSError:
                continue
            for name in entries:
                d = os.path.join(saves, name)
                if not os.path.isfile(os.path.join(d, "level.dat")):
                    continue
                real = os.path.realpath(d)
                if real in seen or any(real.startswith(s + os.sep) for s in skip):
                    continue
                seen.add(real)
                worlds.append(World(real, f"{_instance_label(saves)} · {name}"))
    return worlds


# ---- encrypted files -------------------------------------------------------------

MAGIC = b"MCSB\x01"
CHUNK = 1 << 20


class DecryptError(Exception):
    pass


def _file_key(backup_key: bytes, salt: bytes) -> AESGCM:
    key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"mc-share file " + salt).derive(backup_key)
    return AESGCM(key)


def _nonce(counter: int, last: bool) -> bytes:
    return struct.pack(">Q", counter) + b"\0\0\0" + (b"\1" if last else b"\0")


class EncryptWriter(io.RawIOBase):
    """Write plaintext, get the encrypted file: AES-256-GCM in 1 MiB chunks."""

    def __init__(self, out, backup_key: bytes):
        self.out = out
        salt = os.urandom(16)
        self.aes = _file_key(backup_key, salt)
        self.buf = bytearray()
        self.counter = 0
        out.write(MAGIC + salt)

    def writable(self):
        return True

    def write(self, b):
        self.buf += b
        while len(self.buf) > CHUNK:
            self._flush_chunk(bytes(self.buf[:CHUNK]), False)
            del self.buf[:CHUNK]
        return len(b)

    def _flush_chunk(self, data, last):
        ct = self.aes.encrypt(_nonce(self.counter, last), data, None)
        self.counter += 1
        self.out.write(struct.pack(">I", len(ct)) + ct)

    def finish(self):
        self._flush_chunk(bytes(self.buf), True)
        self.buf.clear()


def decrypt_chunks(inp, backup_key: bytes):
    head = inp.read(len(MAGIC) + 16)
    if len(head) != len(MAGIC) + 16 or not head.startswith(MAGIC):
        raise DecryptError("not an MC Share backup file")
    aes = _file_key(backup_key, head[len(MAGIC):])
    counter = 0
    while True:
        n = inp.read(4)
        if len(n) != 4:
            raise DecryptError("the backup file is cut short")
        (size,) = struct.unpack(">I", n)
        if size > CHUNK + 16:
            raise DecryptError("the backup file is damaged")
        ct = inp.read(size)
        if len(ct) != size:
            raise DecryptError("the backup file is cut short")
        for last in (False, True):
            try:
                data = aes.decrypt(_nonce(counter, last), ct, None)
            except Exception:
                continue
            break
        else:
            raise DecryptError("this backup belongs to someone else, or it is damaged")
        yield data
        counter += 1
        if last:
            return


class _ChunkReader(io.RawIOBase):
    def __init__(self, chunks):
        self.chunks = chunks
        self.buf = b""

    def readable(self):
        return True

    def readinto(self, b):
        while not self.buf:
            try:
                self.buf = next(self.chunks)
            except StopIteration:
                return 0
        n = min(len(b), len(self.buf))
        b[:n] = self.buf[:n]
        self.buf = self.buf[n:]
        return n


def pack_world(world: World, dest: str, backup_key: bytes, files=None):
    """Pack the world's files into one encrypted file at dest."""
    files = world.files() if files is None else files
    tmp = dest + ".part"
    with open(tmp, "wb") as raw:
        enc = EncryptWriter(raw, backup_key)
        with tarfile.open(fileobj=enc, mode="w|", format=tarfile.PAX_FORMAT) as tar:
            for rel, full, _st in files:
                try:
                    # read the whole file first: if Minecraft shrinks it while it's being
                    # copied, a half-written entry would break every file after it
                    with open(full, "rb") as f:
                        st = os.fstat(f.fileno())
                        data = f.read()
                except OSError:
                    # a region file that Minecraft is rewriting right now; it's in the next backup
                    continue
                info = tarfile.TarInfo(rel)
                info.size = len(data)
                info.mtime = int(st.st_mtime)
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(data))
        enc.finish()
    os.replace(tmp, dest)


def unpack_world(src: str, target: str, backup_key: bytes):
    """Unpack an encrypted world file into a new folder. Only world files come out."""
    os.makedirs(target, exist_ok=True)
    count = 0
    with open(src, "rb") as f:
        reader = io.BufferedReader(_ChunkReader(decrypt_chunks(f, backup_key)))
        with tarfile.open(fileobj=reader, mode="r|") as tar:
            for m in tar:
                if not m.isfile() or not is_world_file(m.name, m.size):
                    continue
                out = os.path.join(target, *posixpath.normpath(m.name).split("/"))
                if not os.path.realpath(out).startswith(os.path.realpath(target) + os.sep):
                    continue
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with tar.extractfile(m) as data, open(out, "wb") as w:
                    while True:
                        block = data.read(1 << 20)
                        if not block:
                            break
                        w.write(block)
                count += 1
    return count


def write_encrypted_json(path: str, obj, backup_key: bytes):
    tmp = path + ".part"
    with open(tmp, "wb") as raw:
        enc = EncryptWriter(raw, backup_key)
        enc.write(json.dumps(obj).encode())
        enc.finish()
    os.replace(tmp, path)


def read_encrypted_json(path: str, backup_key: bytes):
    with open(path, "rb") as f:
        return json.loads(b"".join(decrypt_chunks(f, backup_key)))
