"""VAPID keys for web push: `python tasks.py vapid` prints a fresh pair as env lines.

The public key is the browser's `applicationServerKey` (an uncompressed P-256 point);
the private key is the raw 32-byte scalar. Both are base64url without padding."""

import base64
from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@dataclass(frozen=True)
class VapidKeys:
    public: str
    private: str


def generate() -> VapidKeys:
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return VapidKeys(
        public=b64url(point), private=b64url(key.private_numbers().private_value.to_bytes(32))
    )


def main() -> None:
    keys = generate()
    print(f"VAPID_PUBLIC_KEY={keys.public}")
    print(f"VAPID_PRIVATE_KEY={keys.private}")


if __name__ == "__main__":
    main()
