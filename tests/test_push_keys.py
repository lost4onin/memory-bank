import base64

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from memory_bank.push.keys import generate, main


def _raw(value: str) -> bytes:
    assert "=" not in value
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def test_the_public_key_belongs_to_the_private_one() -> None:
    keys = generate()
    private = _raw(keys.private)
    assert len(private) == 32
    derived = ec.derive_private_key(int.from_bytes(private), ec.SECP256R1()).public_key()
    point = derived.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    assert _raw(keys.public) == point
    assert len(point) == 65


def test_each_run_makes_a_new_pair() -> None:
    assert generate() != generate()


def test_the_script_prints_env_lines(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    lines = capsys.readouterr().out.splitlines()
    assert [line.split("=", 1)[0] for line in lines] == ["VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"]
