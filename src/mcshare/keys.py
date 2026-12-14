# SPDX-License-Identifier: GPL-3.0-or-later
"""Who you are to your backup buddies.

Each PC has one secret seed (32 random bytes). From it come:
  * the buddy code: the public key that a friend types into their MC Share,
  * the DHT signing key: only you can change what your backup pointer says,
  * the backup key: the worlds are encrypted with it, so your friend only ever holds
    data they can't read.
The seed, written as the recovery code, is all you need to get your worlds back on a
new PC.
"""

import base64
import hashlib
import hmac
import os

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


class BadCode(ValueError):
    pass


def encode_code(raw: bytes) -> str:
    """32 bytes -> 'ABCDE-FGHIJ-...' (base32 with a 2-byte check, so typos are caught)."""
    data = raw + hashlib.sha256(raw).digest()[:2]
    text = base64.b32encode(data).decode().rstrip("=")
    return "-".join(text[i:i + 5] for i in range(0, len(text), 5))


def decode_code(code: str) -> bytes:
    text = "".join(c for c in code.upper() if c.isalnum())
    text = text.replace("0", "O").replace("1", "I").replace("8", "B")
    try:
        data = base64.b32decode(text + "=" * (-len(text) % 8))
    except Exception:
        raise BadCode("That code has letters that don't belong in it.")
    if len(data) != 34 or hashlib.sha256(data[:32]).digest()[:2] != data[32:]:
        raise BadCode("That code isn't right. Check it for typos.")
    return data[:32]


def _hkdf(secret: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=info).derive(secret)


class Identity:
    def __init__(self, seed: bytes):
        if len(seed) != 32:
            raise ValueError("seed must be 32 bytes")
        self.seed = seed
        self.public = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw)
        # libtorrent signs DHT items with the expanded (ref10) secret key
        h = bytearray(hashlib.sha512(seed).digest())
        h[0] &= 248
        h[31] &= 63
        h[31] |= 64
        self.dht_secret = bytes(h)
        self.backup_key = _hkdf(seed, b"mc-share backup key v1")

    @classmethod
    def new(cls):
        return cls(os.urandom(32))

    @property
    def buddy_code(self) -> str:
        return encode_code(self.public)

    @property
    def recovery_code(self) -> str:
        return encode_code(self.seed)

    def world_file_id(self, world_path: str) -> str:
        """A name for a world's backup file that tells your friend nothing."""
        return hmac.new(self.backup_key, b"world:" + world_path.encode(), "sha256").hexdigest()[:24]

    @staticmethod
    def load_or_create(path: str) -> "Identity":
        try:
            with open(path, "rb") as f:
                seed = f.read()
            if len(seed) == 32:
                return Identity(seed)
        except FileNotFoundError:
            pass
        ident = Identity.new()
        ident.save(path)
        return ident

    def save(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(self.seed)
        os.replace(tmp, path)
