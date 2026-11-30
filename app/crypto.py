"""Version 1 portable envelope. See docs/vault-format.md for the byte layout."""

import json
import os
from dataclasses import asdict

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .models import Entry
from .utils import VaultError

MAGIC = b"SPMV\x01"
SALT_SIZE = 16
NONCE_SIZE = 12
HEADER_SIZE = len(MAGIC) + SALT_SIZE + NONCE_SIZE + 32 + 16
MAX_SIZE = 16 * 1024 * 1024


def wrapping_key(master: str, salt: bytes) -> bytes:
    if not isinstance(master, str) or not 1 <= len(master) <= 4096:
        raise VaultError("Enter a master password of at most 4096 characters.")
    try:
        encoded = master.encode("utf-8")
    except UnicodeEncodeError:
        raise VaultError("Invalid master password text.") from None
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(encoded)


def seal(key: bytes, plaintext: bytes, context: bytes) -> bytes:
    nonce = os.urandom(NONCE_SIZE)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, context)


def unseal(key: bytes, sealed: bytes, context: bytes) -> bytes:
    return AESGCM(key).decrypt(sealed[:NONCE_SIZE], sealed[NONCE_SIZE:], context)


def new_header(master: str) -> tuple[bytes, bytes]:
    if len(master) < 15:
        raise VaultError("Use at least 15 characters for your master password.")
    salt = os.urandom(SALT_SIZE)
    prefix = MAGIC + salt
    key = AESGCM.generate_key(bit_length=256)
    return prefix + seal(wrapping_key(master, salt), key, prefix), key


def unwrap(snapshot: bytes, master: str) -> tuple[bytes, bytes]:
    if not HEADER_SIZE + NONCE_SIZE + 16 <= len(
        snapshot
    ) <= MAX_SIZE or not snapshot.startswith(MAGIC):
        raise VaultError("Unrecognized or incomplete vault format.")
    prefix = snapshot[: len(MAGIC) + SALT_SIZE]
    header = snapshot[:HEADER_SIZE]
    try:
        key = unseal(
            wrapping_key(master, prefix[len(MAGIC) :]), header[len(prefix) :], prefix
        )
    except InvalidTag:
        raise VaultError("Incorrect master password or damaged vault.") from None
    return header, key


def pack(header: bytes, key: bytes, entries: dict[str, Entry]) -> bytes:
    plain = json.dumps(
        [asdict(entry) for entry in entries.values()],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    if HEADER_SIZE + NONCE_SIZE + 16 + len(plain) > MAX_SIZE:
        raise VaultError("The vault exceeds the 16 MiB limit.")
    return header + seal(key, plain, header)


def unpack(snapshot: bytes, header: bytes, key: bytes) -> dict[str, Entry]:
    if (
        not snapshot.startswith(header)
        or not HEADER_SIZE + NONCE_SIZE + 16 <= len(snapshot) <= MAX_SIZE
    ):
        raise VaultError("This snapshot belongs to another vault or is damaged.")
    try:
        records = json.loads(unseal(key, snapshot[HEADER_SIZE:], header))
        if not isinstance(records, list):
            raise TypeError
        entries = [Entry(**record) for record in records]
        result = {entry.id: entry for entry in entries}
        if len(result) != len(entries):
            raise ValueError
    except (InvalidTag, ValueError, TypeError, RecursionError, VaultError):
        raise VaultError("Vault data failed authentication or validation.") from None
    return result
