from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from memory_bank.auth.email_index import EmailIndex
from memory_bank.auth.oauth import Identity
from memory_bank.auth.passwords import LINK_LIFETIME, AlreadyOpen, NewLink, Passwords
from memory_bank.auth.users import account_for, sign_ins
from memory_bank.db.models import PasswordLogin, User

NOW = datetime(2026, 12, 11, 9, tzinfo=UTC)
EMAILS = EmailIndex(b"k" * 32)
PASSWORDS = Passwords(PasswordHasher(time_cost=1, memory_cost=8, parallelism=1), EMAILS)


def _sign_up(
    db: Session,
    email: str = "ada@example.com",
    password: str = "correct horse",  # noqa: S107 (a test value)
) -> str:
    with db.begin():
        outcome = PASSWORDS.sign_up(db, email, password, "Ada", NOW)
    assert isinstance(outcome, NewLink)
    return outcome.token


def test_a_sign_up_keeps_only_hashes(db: Session) -> None:
    token = _sign_up(db)
    login = db.scalars(select(PasswordLogin)).one()
    assert login.email_key == EMAILS.key("ada@example.com")
    assert login.password_hash.startswith("$argon2id$")
    assert "correct horse" not in login.password_hash
    assert login.link_hash is not None
    assert token not in login.link_hash
    assert login.user_id is None


def test_the_link_opens_an_account_once(db: Session) -> None:
    token = _sign_up(db)
    with db.begin():
        user_id = PASSWORDS.follow_link(db, token, NOW)
    with db.begin():
        assert PASSWORDS.follow_link(db, token, NOW) is None
    assert user_id is not None
    assert sign_ins(db, user_id) == ["password"]


def test_an_old_link_opens_nothing(db: Session) -> None:
    token = _sign_up(db)
    with db.begin():
        assert PASSWORDS.follow_link(db, token, NOW + LINK_LIFETIME) is None
        assert PASSWORDS.follow_link(db, "made-up", NOW) is None


def test_signing_up_again_while_waiting_replaces_the_first_link(db: Session) -> None:
    first = _sign_up(db, password="squatter's guess")
    second = _sign_up(db, password="the real owner")
    with db.begin():
        assert PASSWORDS.follow_link(db, first, NOW) is None
        assert PASSWORDS.follow_link(db, second, NOW) is not None


def test_a_followed_link_joins_the_account_holding_that_verified_email(db: Session) -> None:
    with db.begin():
        google = account_for(db, Identity("google", "g-1", "Ada", "ADA@example.com"), EMAILS, NOW)
    token = _sign_up(db)
    with db.begin():
        assert PASSWORDS.follow_link(db, token, NOW + timedelta(minutes=5)) == google
    assert sign_ins(db, google) == ["google", "password"]


def test_deleting_the_account_takes_its_password_with_it(db: Session) -> None:
    token = _sign_up(db)
    with db.begin():
        user_id = PASSWORDS.follow_link(db, token, NOW)
        db.execute(delete(User).where(User.id == user_id))
    assert db.scalars(select(PasswordLogin)).all() == []


def test_an_address_that_already_has_a_password_is_not_reopened(db: Session) -> None:
    token = _sign_up(db)
    with db.begin():
        PASSWORDS.follow_link(db, token, NOW)
        again = PASSWORDS.sign_up(db, "ada@example.com", "another one!", "Eve", NOW)
    assert again == AlreadyOpen()
    assert db.scalars(select(PasswordLogin)).one().display_name == "Ada"


def test_the_password_opens_the_account_only_after_the_link(db: Session) -> None:
    token = _sign_up(db)
    with db.begin():
        assert PASSWORDS.sign_in(db, "ada@example.com", "correct horse") is None
        user_id = PASSWORDS.follow_link(db, token, NOW)
    with db.begin():
        assert PASSWORDS.sign_in(db, " ADA@example.com", "correct horse") == user_id
        assert PASSWORDS.sign_in(db, "ada@example.com", "correct horsf") is None
        assert PASSWORDS.sign_in(db, "eve@example.com", "correct horse") is None


def test_a_weaker_old_hash_is_upgraded_on_sign_in(db: Session) -> None:
    token = _sign_up(db)
    with db.begin():
        PASSWORDS.follow_link(db, token, NOW)
    stronger = Passwords(PasswordHasher(time_cost=2, memory_cost=8, parallelism=1), EMAILS)
    with db.begin():
        assert stronger.sign_in(db, "ada@example.com", "correct horse") is not None
    assert (
        db.scalars(select(PasswordLogin)).one().password_hash.startswith("$argon2id$v=19$m=8,t=2")
    )
