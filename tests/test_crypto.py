import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st

from memory_bank.crypto import CryptoError, EnvelopeCipher

KEY_A = bytes(range(32))
KEY_B = bytes(range(32, 64))
ALICE = uuid.UUID("00000000-0000-4000-8000-00000000000a")
BOB = uuid.UUID("00000000-0000-4000-8000-00000000000b")


def _cipher(current: int = 1) -> EnvelopeCipher:
    return EnvelopeCipher({1: KEY_A, 2: KEY_B}, current_key_id=current)


@given(plaintext=st.binary(max_size=6000), user=st.uuids())
def test_round_trip_for_any_bytes_and_user(plaintext: bytes, user: uuid.UUID) -> None:
    cipher = _cipher()
    assert cipher.decrypt(user, cipher.encrypt(user, plaintext)) == plaintext


def test_envelope_layout_and_no_plaintext_leak() -> None:
    blob = _cipher(current=2).encrypt(ALICE, b"my cat was called Biscuit")
    assert blob[0] == 1
    assert blob[1] == 2
    assert b"Biscuit" not in blob


def test_another_user_cannot_decrypt() -> None:
    cipher = _cipher()
    assert cipher.decrypt(BOB, cipher.encrypt(ALICE, b"secret")) is CryptoError.TAMPERED


@pytest.mark.parametrize("position", [1, 2, 13, 14, -1])
def test_any_flipped_byte_is_detected(position: int) -> None:
    cipher = _cipher()
    blob = bytearray(cipher.encrypt(ALICE, b"hello"))
    blob[position] ^= 0x01
    assert isinstance(cipher.decrypt(ALICE, bytes(blob)), CryptoError)


def test_flipping_the_key_id_to_another_known_key_is_still_tampering() -> None:
    cipher = _cipher()
    blob = bytearray(cipher.encrypt(ALICE, b"hello"))
    blob[1] = 2
    assert cipher.decrypt(ALICE, bytes(blob)) is CryptoError.TAMPERED


def test_unknown_version_key_and_truncation() -> None:
    cipher = _cipher()
    blob = cipher.encrypt(ALICE, b"hello")
    assert cipher.decrypt(ALICE, b"\x09" + blob[1:]) is CryptoError.UNKNOWN_VERSION
    assert cipher.decrypt(ALICE, blob[:1] + b"\x07" + blob[2:]) is CryptoError.UNKNOWN_KEY
    assert cipher.decrypt(ALICE, blob[:20]) is CryptoError.TRUNCATED


def test_old_key_still_decrypts_after_the_current_key_changes() -> None:
    old = _cipher(current=1).encrypt(ALICE, b"last year")
    assert _cipher(current=2).decrypt(ALICE, old) == b"last year"


def test_nonce_comes_from_the_injected_source() -> None:
    cipher = EnvelopeCipher({1: KEY_A}, 1, random_bytes=lambda n: b"\x00" * n)
    assert cipher.encrypt(ALICE, b"x")[2:14] == b"\x00" * 12


def test_fresh_nonces_make_equal_plaintexts_differ() -> None:
    cipher = _cipher()
    assert cipher.encrypt(ALICE, b"same") != cipher.encrypt(ALICE, b"same")


@pytest.mark.parametrize(
    ("keys", "current"), [({1: KEY_A}, 2), ({1: b"short"}, 1), ({300: KEY_A}, 300)]
)
def test_bad_key_rings_fail_fast(keys: dict[int, bytes], current: int) -> None:
    with pytest.raises(ValueError, match="key"):
        EnvelopeCipher(keys, current)
