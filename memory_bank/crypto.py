"""Encryption at rest. Each user gets an AES-256-GCM key derived with HKDF from a
master key and their user id. Envelope: version (1) | key_id (1) | nonce (12) | ciphertext.

The header and the user id are authenticated, so a blob copied to another user's row,
or with its header edited, fails to decrypt instead of decrypting wrongly."""

import os
import uuid
from collections.abc import Callable, Mapping
from enum import StrEnum

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION = 1
KEY_BYTES = 32
_NONCE_BYTES = 12
_HEADER_BYTES = 2
_TAG_BYTES = 16


class CryptoError(StrEnum):
    TRUNCATED = "truncated"
    UNKNOWN_VERSION = "unknown_version"
    UNKNOWN_KEY = "unknown_key"
    TAMPERED = "tampered"


class EnvelopeCipher:
    def __init__(
        self,
        master_keys: Mapping[int, bytes],
        current_key_id: int,
        random_bytes: Callable[[int], bytes] = os.urandom,
    ) -> None:
        if current_key_id not in master_keys:
            raise ValueError("current key id has no key")
        for key_id, key in master_keys.items():
            if not 0 <= key_id <= 255 or len(key) != KEY_BYTES:
                raise ValueError("master keys must be 32 bytes with ids 0 to 255")
        self._master_keys = dict(master_keys)
        self._current_key_id = current_key_id
        self._random_bytes = random_bytes

    def _user_key(self, key_id: int, user_id: uuid.UUID) -> AESGCM:
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=KEY_BYTES,
            salt=None,
            info=b"memory-bank/user-key/v1/" + user_id.bytes,
        )
        return AESGCM(hkdf.derive(self._master_keys[key_id]))

    def encrypt(self, user_id: uuid.UUID, plaintext: bytes) -> bytes:
        header = bytes([VERSION, self._current_key_id])
        nonce = self._random_bytes(_NONCE_BYTES)
        sealed = self._user_key(self._current_key_id, user_id).encrypt(
            nonce, plaintext, header + user_id.bytes
        )
        return header + nonce + sealed

    def decrypt(self, user_id: uuid.UUID, blob: bytes) -> bytes | CryptoError:
        if len(blob) < _HEADER_BYTES + _NONCE_BYTES + _TAG_BYTES:
            return CryptoError.TRUNCATED
        version, key_id = blob[0], blob[1]
        if version != VERSION:
            return CryptoError.UNKNOWN_VERSION
        if key_id not in self._master_keys:
            return CryptoError.UNKNOWN_KEY
        nonce = blob[_HEADER_BYTES : _HEADER_BYTES + _NONCE_BYTES]
        try:
            return self._user_key(key_id, user_id).decrypt(
                nonce, blob[_HEADER_BYTES + _NONCE_BYTES :], blob[:_HEADER_BYTES] + user_id.bytes
            )
        except InvalidTag:
            return CryptoError.TAMPERED
