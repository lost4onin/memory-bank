"""Email addresses are never stored. An account keeps a keyed hash of its verified address: enough
to recognise the same person signing in another way, useless to anyone reading the database."""

import hashlib
import hmac

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


class EmailIndex:
    def __init__(self, master_key: bytes) -> None:
        hkdf = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=None, info=b"memory-bank/email-index/v1"
        )
        self._key = hkdf.derive(master_key)

    def key(self, email: str) -> str:
        normal = email.strip().casefold()
        return hmac.new(self._key, normal.encode(), hashlib.sha256).hexdigest()
