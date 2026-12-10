import base64
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from memory_bank.auth.email_index import EmailIndex
from memory_bank.auth.oauth import Identity
from memory_bank.auth.users import account_for, sign_ins
from memory_bank.db.models import User

NOW = datetime(2026, 12, 10, 9, tzinfo=UTC)
EMAILS = EmailIndex(b"k" * 32)


def _open(db: Session, identity: Identity) -> uuid.UUID:
    with db.begin():
        return account_for(db, identity, EMAILS, NOW)


def _users(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User)) or 0


def test_the_same_verified_email_on_two_providers_is_one_account(db: Session) -> None:
    google = _open(db, Identity("google", "g-1", "Ada", "Ada@Example.com"))
    github = _open(db, Identity("github", "42", "ada", " ada@example.com "))
    assert google == github
    assert sign_ins(db, google) == ["github", "google"]
    assert _users(db) == 1


def test_an_unverified_email_never_joins_an_account(db: Session) -> None:
    google = _open(db, Identity("google", "g-1", "Ada", "ada@example.com"))
    stranger = _open(db, Identity("github", "42", "mallory"))
    assert stranger != google
    assert _users(db) == 2


def test_an_account_without_an_email_cannot_be_claimed_by_one(db: Session) -> None:
    first = _open(db, Identity("github", "42", "ada"))
    second = _open(db, Identity("google", "g-1", "Ada", "ada@example.com"))
    assert first != second


def test_an_older_account_learns_its_email_on_the_next_sign_in(db: Session) -> None:
    first = _open(db, Identity("google", "g-1", "Ada"))
    assert _open(db, Identity("google", "g-1", "Ada", "ada@example.com")) == first
    assert _open(db, Identity("github", "42", "ada", "ada@example.com")) == first


def test_an_email_already_held_elsewhere_is_not_moved(db: Session) -> None:
    holder = _open(db, Identity("github", "42", "ada", "ada@example.com"))
    older = _open(db, Identity("google", "g-1", "Ada"))
    _open(db, Identity("google", "g-1", "Ada", "ada@example.com"))
    assert db.get_one(User, older).email_key is None
    assert db.get_one(User, holder).email_key == EMAILS.key("ada@example.com")


def test_the_email_index_is_keyed_and_never_the_address() -> None:
    key = EMAILS.key("ada@example.com")
    assert "ada" not in key
    assert len(key) == 64
    assert EmailIndex(base64.b64decode("a" * 43 + "=")).key("ada@example.com") != key
